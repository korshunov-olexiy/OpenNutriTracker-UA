from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

from bs4 import BeautifulSoup

from fooddb.models import (
    NutrientValue,
    ProductRecord,
    SourceInfo,
    SourceRecord,
    TrustStatus,
)
from fooddb.normalization.barcode import classify_and_validate_barcode
from fooddb.normalization.text import extract_fat_percent, normalize_brand, normalize_name, slugify
from fooddb.normalization.units import parse_weight_or_volume
from fooddb.sources.atb import extract_nutrition_from_uk_text
from fooddb.sources.base import BaseSourceAdapter


class GenericJsonLdStoreAdapter(BaseSourceAdapter):
    """Generic local_only schema.org/Product HTML snapshot adapter for Ukrainian chains."""

    enabled_by_default = False

    def __init__(self, source_info: SourceInfo, blocked_reason: str | None = None) -> None:
        self.source_info = source_info
        self.blocked_reason = blocked_reason

    def discover(self, data_dir: Path, limit: int | None = None) -> list[str]:
        if self.blocked_reason:
            return []
        snap_dir = data_dir / "local_only" / self.source_info.code
        if not snap_dir.exists():
            return []
        files = sorted(str(p) for p in snap_dir.glob("*.html"))
        return files[:limit] if limit else files

    def fetch(self, data_dir: Path, *, limit: int | None = None, resume: bool = True) -> list[Path]:
        return [Path(p) for p in self.discover(data_dir, limit=limit)]

    def parse(self, raw_paths: list[Path], *, limit: int | None = None) -> Iterator[ProductRecord]:
        if self.blocked_reason:
            return
        ts = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        yielded = 0
        for path in raw_paths:
            if not path.exists():
                continue
            soup = BeautifulSoup(path.read_text(encoding="utf-8", errors="replace"), "html.parser")
            ld_prod: dict[str, Any] = {}
            for ld in soup.find_all("script", type="application/ld+json"):
                if not ld.string:
                    continue
                try:
                    obj = json.loads(ld.string)
                except json.JSONDecodeError:
                    continue
                if isinstance(obj, dict) and obj.get("@type") == "Product":
                    ld_prod = obj
                    break
            desc = normalize_name(str(ld_prod.get("description") or ""))
            if self.source_info.code == "roshen":
                block = soup.select_one(".product-info__composition")
                desc = block.get_text(" ", strip=True) if block else ""
            elif self.source_info.code == "milkalliance":
                if not soup.h1 or not soup.title:
                    continue
                tables = [table.get_text(" ", strip=True) for table in soup.select("table")]
                desc = next((t for t in tables if "цінність на 100" in t.lower()), "")
                details = " ".join(tables)
                codes = re.findall(r"Штрих-код\s+(\d{13})\b", details)
                if len(codes) != 1:
                    continue
                ld_prod = {
                    "name": soup.h1.get_text(" ", strip=True),
                    "brand": soup.title.get_text(strip=True).partition(" - ТМ ")[2],
                    "gtin13": codes[0],
                    "sku": codes[0],
                }
                weight = re.search(r"Маса нетто\s+([\d.,]+\s*(?:кг|г|мл|л))\b", details)
                if weight:
                    ld_prod["name"] += " " + weight[1]
            raw_title = ld_prod.get("name")
            if not raw_title:
                continue
            name_uk = normalize_name(str(raw_title))
            basis_match = re.search(r"на\s+100\s*(мл|г)\b", desc, re.I)
            if not basis_match:
                continue
            basis = "per_100ml" if basis_match[1].lower() == "мл" else "per_100g"
            parsed_nut = extract_nutrition_from_uk_text(desc[basis_match.end():])
            nutrients = {
                (k, basis): NutrientValue(
                    k, v, "kcal" if k == "energy_kcal" else "kJ" if k == "energy_kj" else "g",
                    basis, TrustStatus.UNVERIFIED.value, self.source_info.code, ts, 4,
                )
                for k, v in parsed_nut.items()
            }
            brand_obj = ld_prod.get("brand")
            brand_raw = brand_obj.get("name") if isinstance(brand_obj, dict) else brand_obj
            barcodes = []
            for gk in ("gtin13", "gtin14", "gtin12", "gtin8", "gtin"):
                bc = classify_and_validate_barcode(ld_prod.get(gk), source_code=self.source_info.code)
                if bc:
                    barcodes.append(bc)
            net_w, net_v = parse_weight_or_volume(name_uk)
            ext_id = str(ld_prod.get("sku") or slugify(name_uk))
            yield ProductRecord(
                slug=f"{self.source_info.code}-{ext_id}",
                product_kind="packaged",
                name_uk=name_uk,
                brand=normalize_brand(str(brand_raw)) if brand_raw else None,
                countries_sold=["UKRAINE"],
                net_weight_g=net_w,
                net_volume_ml=net_v,
                default_basis=basis,
                preparation_state="ready",
                fat_percent=extract_fat_percent(name_uk),
                trust_status=TrustStatus.UNVERIFIED.value,
                trust_rank=4,
                ua_relevance_score=9.0,
                verified_at=ts,
                barcodes=barcodes,
                nutrients=nutrients,
                primary_source_code=self.source_info.code,
                source_records=[
                    SourceRecord(
                        source_code=self.source_info.code,
                        external_id=ext_id,
                        source_url=ld_prod.get("url"),
                        fetched_at=ts,
                    )
                ],
            )
            yielded += 1
            if limit is not None and yielded >= limit:
                return


def build_additional_store_adapters() -> dict[str, BaseSourceAdapter]:
    return {
        "roshen": GenericJsonLdStoreAdapter(
            SourceInfo("roshen", "ROSHEN", "https://roshenstores.com/",
                       "PROPRIETARY_NO_REDISTRIBUTION", "local_only", 4)
        ),
        "milkalliance": GenericJsonLdStoreAdapter(
            SourceInfo("milkalliance", "Молочний альянс", "https://milkalliance.com.ua/",
                       "PROPRIETARY_NO_REDISTRIBUTION", "local_only", 4)
        ),
        "varus": GenericJsonLdStoreAdapter(
            SourceInfo(
                code="varus",
                name="Varus (varus.ua — local_only)",
                homepage_url="https://varus.ua/",
                license_code="PROPRIETARY_NO_REDISTRIBUTION",
                distribution_scope="local_only",
                default_trust_rank=4,
                notes="robots.txt 200; sitemap-index.xml returned 404 (2026-12-27). Local snapshot JSON-LD parser.",
            ),
        ),
        "fora": GenericJsonLdStoreAdapter(
            SourceInfo(
                code="fora",
                name="Фора (fora.ua — local_only)",
                homepage_url="https://fora.ua/",
                license_code="PROPRIETARY_NO_REDISTRIBUTION",
                distribution_scope="local_only",
                default_trust_rank=4,
                notes="robots.txt & sitemap.xml 200 (2026-12-27). Redistribution not confirmed; local_only.",
            ),
        ),
        "auchan": GenericJsonLdStoreAdapter(
            SourceInfo(
                code="auchan",
                name="Ашан (auchan.ua — local_only)",
                homepage_url="https://auchan.ua/",
                license_code="PROPRIETARY_NO_REDISTRIBUTION",
                distribution_scope="local_only",
                default_trust_rank=4,
                notes="robots.txt & media/sitemap_ua.xml 200 (2026-12-27). Redistribution not confirmed; local_only.",
            ),
        ),
        "novus": GenericJsonLdStoreAdapter(
            SourceInfo(
                code="novus",
                name="Novus (novus.online -> novus.zakaz.ua — BLOCKED)",
                homepage_url="https://novus.online/",
                license_code="PROPRIETARY_NO_REDISTRIBUTION",
                distribution_scope="local_only",
                default_trust_rank=4,
                notes="301 redirect to novus.zakaz.ua returns HTTP 403 Cloudflare Managed Challenge (2026-12-27). Disabled.",
            ),
            blocked_reason="BLOCKED_ANTIBOT: Cloudflare Managed Challenge on novus.zakaz.ua",
        ),
        "metro": GenericJsonLdStoreAdapter(
            SourceInfo(
                code="metro",
                name="Metro (metro.ua — BLOCKED)",
                homepage_url="https://www.metro.ua/",
                license_code="PROPRIETARY_NO_REDISTRIBUTION",
                distribution_scope="local_only",
                default_trust_rank=4,
                notes="HTTP 403 Akamai WAF even on robots.txt (2026-12-27). Disabled.",
            ),
            blocked_reason="BLOCKED_WAF: Akamai HTTP 403 on metro.ua",
        ),
    }
