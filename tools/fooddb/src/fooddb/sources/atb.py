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
from fooddb.normalization.text import (
    extract_fat_percent,
    normalize_brand,
    normalize_name,
    slugify,
)
from fooddb.normalization.units import (
    kcal_to_kj,
    kj_to_kcal,
    parse_float_ua,
    parse_weight_or_volume,
    salt_g_to_sodium_mg,
)
from fooddb.sources.base import BaseSourceAdapter

# Regex patterns for extracting nutrition embedded inside ATB Ukrainian composition/description text
_NUM = r"(\d+(?:[.,]\d+)?)"
_PROTEINS_RE = re.compile(rf"білк(?:и|ів)\s*[:\-–—]?\s*{_NUM}\s*(?:г|g)", re.IGNORECASE)
_FATS_RE = re.compile(rf"(?<!насичені\s)жир(?:и|ів)\s*[:\-–—]?\s*{_NUM}\s*(?:г|g)", re.IGNORECASE)
_SAT_FATS_RE = re.compile(rf"насичен(?:і|их)\s*(?:жирн\w+\s*кислот\w*|жир(?:и|ів))?\s*[:\-–—]?\s*{_NUM}\s*(?:г|g)", re.IGNORECASE)
_CARBS_RE = re.compile(rf"вуглевод(?:и|ів)\s*[:\-–—]?\s*{_NUM}\s*(?:г|g)", re.IGNORECASE)
_SUGARS_RE = re.compile(rf"(?:з\s*них\s*)?цукр(?:и|ів|у)\s*[:\-–—]?\s*{_NUM}\s*(?:г|g)", re.IGNORECASE)
_SALT_RE = re.compile(rf"сіль|солі\s*[:\-–—]?\s*{_NUM}\s*(?:г|g)", re.IGNORECASE)
_SALT_VAL_RE = re.compile(rf"(?:сіль|солі)\s*[:\-–—]?\s*{_NUM}\s*(?:г|g)", re.IGNORECASE)
_KCAL_RE = re.compile(rf"{_NUM}\s*(?:ккал|kcal)", re.IGNORECASE)
_KJ_RE = re.compile(rf"{_NUM}\s*(?:кдж|kj)", re.IGNORECASE)
_COMPOSITION_SPLIT_RE = re.compile(r"(?:поживна|харчова|енергетична)\s+цінність", re.IGNORECASE)


def extract_nutrition_from_uk_text(text: str) -> dict[str, float]:
    """Extract nutrition facts (kcal, kJ, proteins, fat, saturated_fat, carbs, sugars, salt)
    embedded inside Ukrainian product composition/description text (common on ATB product pages)."""
    if not text:
        return {}
    cleaned = normalize_name(text)
    found: dict[str, float] = {}

    for key, pattern in [
        ("energy_kcal", _KCAL_RE),
        ("energy_kj", _KJ_RE),
        ("proteins", _PROTEINS_RE),
        ("fat", _FATS_RE),
        ("saturated_fat", _SAT_FATS_RE),
        ("carbohydrates", _CARBS_RE),
        ("sugars", _SUGARS_RE),
        ("salt", _SALT_VAL_RE),
    ]:
        m = pattern.search(cleaned)
        if m:
            val = parse_float_ua(m.group(1))
            if val is not None:
                found[key] = val

    if "energy_kcal" not in found and "energy_kj" in found:
        found["energy_kcal"] = kj_to_kcal(found["energy_kj"])
    elif "energy_kj" not in found and "energy_kcal" in found:
        found["energy_kj"] = kcal_to_kj(found["energy_kcal"])

    return found


def parse_atb_html(html_text: str, source_url: str | None = None, fetched_at: str | None = None) -> ProductRecord | None:
    """Parse an ATB product HTML snapshot (local_only), including nutrition embedded in composition text."""
    ts = fetched_at or datetime.now(timezone.utc).strftime("%Y-%m-%d")
    soup = BeautifulSoup(html_text, "html.parser")

    ld_product: dict[str, Any] = {}
    for ld in soup.find_all("script", type="application/ld+json"):
        if not ld.string:
            continue
        try:
            obj = json.loads(ld.string)
        except json.JSONDecodeError:
            continue
        if isinstance(obj, dict) and obj.get("@type") == "Product":
            ld_product = obj
            break

    h1 = soup.find("h1")
    raw_title = ld_product.get("name") or (h1.get_text(" ", strip=True) if h1 else None)
    if not raw_title:
        return None
    name_uk = normalize_name(str(raw_title))
    if not name_uk:
        return None

    # Gather product characteristics & description blocks
    full_desc = normalize_name(str(ld_product.get("description") or ""))
    char_blocks = soup.select(".product-characteristics, .product-about, .product-description")
    extra_text = " ".join(normalize_name(b.get_text(" ", strip=True)) for b in char_blocks)
    combined_text = f"{full_desc} {extra_text}".strip()

    basis = "per_100ml" if "100 мл" in combined_text.lower() or "100мл" in combined_text.lower() else "per_100g"
    parsed_nut = extract_nutrition_from_uk_text(combined_text)

    nutrients: dict[tuple[str, str], NutrientValue] = {}
    unit_map = {
        "energy_kcal": "kcal",
        "energy_kj": "kJ",
        "proteins": "g",
        "fat": "g",
        "saturated_fat": "g",
        "carbohydrates": "g",
        "sugars": "g",
        "salt": "g",
    }
    for k, v in parsed_nut.items():
        nutrients[(k, basis)] = NutrientValue(
            nutrient_code=k,
            value=v,
            unit=unit_map[k],
            basis=basis,
            data_status=TrustStatus.UNVERIFIED.value,
            source_code="atb",
            verified_at=ts,
            trust_rank=4,
        )
    if ("salt", basis) in nutrients:
        salt_v = nutrients[("salt", basis)].value
        if salt_v is not None:
            nutrients[("sodium", basis)] = NutrientValue(
                "sodium", salt_g_to_sodium_mg(salt_v), "mg", basis, TrustStatus.CALCULATED.value, "atb", ts, 4
            )

    # Separate ingredients text before nutrition facts section if present
    ingredients_uk: str | None = None
    m_comp = re.search(r"склад\s*:\s*(.+)", combined_text, re.IGNORECASE)
    if m_comp:
        comp_part = _COMPOSITION_SPLIT_RE.split(m_comp.group(1))[0]
        ingredients_uk = normalize_name(comp_part.strip(" .;")) or None

    brand_obj = ld_product.get("brand")
    brand_raw = brand_obj.get("name") if isinstance(brand_obj, dict) else brand_obj
    brand = normalize_brand(str(brand_raw)) if brand_raw else None

    net_weight_g, net_volume_ml = parse_weight_or_volume(name_uk)
    barcodes = []
    for gk in ("gtin13", "gtin14", "gtin12", "gtin8", "gtin"):
        bc = classify_and_validate_barcode(ld_product.get(gk), source_code="atb")
        if bc:
            barcodes.append(bc)

    ext_id = str(ld_product.get("sku") or slugify(name_uk))
    return ProductRecord(
        slug=f"atb-{ext_id}",
        product_kind="packaged",
        name_uk=name_uk,
        brand=brand,
        countries_sold=["UKRAINE"],
        net_weight_g=net_weight_g,
        net_volume_ml=net_volume_ml,
        default_basis=basis,
        preparation_state="ready",
        fat_percent=extract_fat_percent(name_uk),
        trust_status=TrustStatus.UNVERIFIED.value,
        trust_rank=4,
        ua_relevance_score=10.0,
        verified_at=ts,
        barcodes=barcodes,
        nutrients=nutrients,
        ingredients_text_uk=ingredients_uk,
        primary_source_code="atb",
        source_records=[
            SourceRecord(
                source_code="atb",
                external_id=ext_id,
                source_url=source_url or ld_product.get("url"),
                fetched_at=ts,
            )
        ],
    )


class AtbAdapter(BaseSourceAdapter):
    """ATB (atbmarket.com) local_only adapter.
    Live sitemap crawl returned HTTP 403 on 2026-12-27; adapter never bypasses bot protection
    and parses only user-supplied local HTML snapshots."""

    source_info = SourceInfo(
        code="atb",
        name="АТБ (atbmarket.com — local_only)",
        homepage_url="https://www.atbmarket.com/",
        license_code="PROPRIETARY_NO_REDISTRIBUTION",
        distribution_scope="local_only",
        default_trust_rank=4,
        notes="robots.txt allows /product/* but sitemap.xml returned HTTP 403 (2026-12-27). Local snapshot parser only; no anti-bot bypass.",
    )
    enabled_by_default = False

    def discover(self, data_dir: Path, limit: int | None = None) -> list[str]:
        snap_dir = data_dir / "local_only" / "atb"
        if not snap_dir.exists():
            return []
        files = sorted(str(p) for p in snap_dir.glob("*.html"))
        return files[:limit] if limit else files

    def fetch(self, data_dir: Path, *, limit: int | None = None, resume: bool = True) -> list[Path]:
        return [Path(p) for p in self.discover(data_dir, limit=limit)]

    def parse(self, raw_paths: list[Path], *, limit: int | None = None) -> Iterator[ProductRecord]:
        yielded = 0
        for path in raw_paths:
            if not path.exists():
                continue
            rec = parse_atb_html(path.read_text(encoding="utf-8", errors="replace"))
            if rec is not None:
                yield rec
                yielded += 1
                if limit is not None and yielded >= limit:
                    return
