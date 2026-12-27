from __future__ import annotations

import json
import re
import xml.etree.ElementTree as ET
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
    parse_float_ua,
    parse_weight_or_volume,
    salt_g_to_sodium_mg,
)
from fooddb.sources.base import (
    BaseSourceAdapter,
    CheckpointStore,
    PoliteHttpClient,
    PoliteHttpConfig,
)

SILPO_SITEMAP_INDEX = "https://silpo.ua/all-sitemaps.xml"
_FOOD_SITEMAP_KEYWORDS = (
    "molochni", "frukty-ovochi", "m-iaso", "ryba", "syry", "khlib",
    "bakaliia", "kovbasni", "zdorove", "napoi", "solodoshchi", "zamorozhena",
    "sousy", "vlasni-marky", "lavka-tradytsii", "gotovi-stravy",
)
_KCAL_KJ_RE = re.compile(r"(\d+(?:[.,]\d+)?)\s*/\s*(\d+(?:[.,]\d+)?)")
_ALLERGEN_KEYWORDS_UK: dict[str, tuple[str, ...]] = {
    "milk": ("молоко", "вершки", "сироватка", "лактоза", "масло вершкове", "казеїн"),
    "gluten": ("глютен", "пшениця", "пшеничне", "жито", "житнє", "ячмінь", "овес"),
    "eggs": ("яйця", "яєчний", "меланж", "яєчного"),
    "soybeans": ("соя", "соєвий", "соєва", "соєвого"),
    "peanuts": ("арахіс", "арахісу"),
    "tree_nuts": ("горіх", "мигдаль", "фундук", "кеш'ю", "волоськ"),
    "fish": ("риба", "лосось", "оселедець", "тунець", "скумбрія", "хек"),
    "sesame": ("кунжут", "кунжуту"),
    "mustard": ("гірчиця", "гірчичн"),
    "celery": ("селера", "селери"),
    "sulphites": ("сульфіт", "діоксид сірки"),
}


def parse_silpo_html(html_text: str, source_url: str | None = None, fetched_at: str | None = None) -> ProductRecord | None:
    """Parse a Silpo product page using embedded `<script id='xProduct'>` + JSON-LD `schema.org/Product`.
    Strictly separates Silpo internal `externalProductId` / `mpn` from GTIN/EAN."""
    ts = fetched_at or datetime.now(timezone.utc).strftime("%Y-%m-%d")
    soup = BeautifulSoup(html_text, "html.parser")

    xproduct_tag = soup.find("script", id="xProduct")
    xproduct: dict[str, Any] = {}
    if xproduct_tag and xproduct_tag.string:
        try:
            xproduct = json.loads(xproduct_tag.string)
        except json.JSONDecodeError:
            xproduct = {}

    ld_product: dict[str, Any] = {}
    breadcrumbs: list[str] = []
    for ld in soup.find_all("script", type="application/ld+json"):
        if not ld.string:
            continue
        try:
            obj = json.loads(ld.string)
        except json.JSONDecodeError:
            continue
        if isinstance(obj, dict):
            if obj.get("@type") == "Product":
                ld_product = obj
            elif obj.get("@type") == "BreadcrumbList":
                for el in obj.get("itemListElement", []):
                    nm = el.get("name")
                    if nm and nm != "Головна":
                        breadcrumbs.append(normalize_name(str(nm)))

    raw_title = xproduct.get("title") or ld_product.get("name")
    if not raw_title:
        return None
    name_uk = normalize_name(str(raw_title))
    if not name_uk:
        return None

    # Parse weight/volume from JSON-LD name or title (Silpo appends '180г' in LD name)
    net_weight_g, net_volume_ml = parse_weight_or_volume(str(ld_product.get("name") or raw_title))

    brand: str | None = None
    manufacturer: str | None = None
    country: str | None = None
    ingredients_uk: str | None = None
    allergens_text: str = ""
    nutrients: dict[tuple[str, str], NutrientValue] = {}
    basis = "per_100g"

    for group in xproduct.get("attributeGroups", []):
        gkey = str(group.get("key") or "").lower()
        gtag = str(group.get("tag") or "").lower()
        if "100 мл" in gtag or "100мл" in gtag:
            basis = "per_100ml"
        attrs = group.get("attributes") or []

        if gkey in ("composition", "ingredients"):
            parts: list[str] = []
            for a in attrs:
                val = (a.get("value") or {}).get("title")
                if val:
                    parts.append(normalize_name(str(val)))
            if parts and not ingredients_uk:
                ingredients_uk = ", ".join(parts)

        elif gkey == "generalinfo":
            for a in attrs:
                akey = str((a.get("attribute") or {}).get("key") or "").lower()
                val = (a.get("value") or {}).get("title")
                if not val:
                    continue
                sval = normalize_name(str(val))
                if akey == "brand":
                    brand = normalize_brand(sval)
                elif akey == "country":
                    country = sval
                elif akey in ("manufacturer", "producer"):
                    manufacturer = sval
                elif akey == "allergens":
                    allergens_text = sval

        elif gkey == "nutrient":
            for a in attrs:
                akey = str((a.get("attribute") or {}).get("key") or "").lower()
                val = (a.get("value") or {}).get("title")
                if val is None:
                    continue
                if akey == "calorie":
                    sval = str(val)
                    m = _KCAL_KJ_RE.search(sval)
                    if m:
                        kcal = parse_float_ua(m.group(1))
                        kj = parse_float_ua(m.group(2))
                        if kcal is not None:
                            nutrients[("energy_kcal", basis)] = NutrientValue(
                                "energy_kcal", kcal, "kcal", basis, TrustStatus.UNVERIFIED.value, "silpo", ts, 4
                            )
                        if kj is not None:
                            nutrients[("energy_kj", basis)] = NutrientValue(
                                "energy_kj", kj, "kJ", basis, TrustStatus.UNVERIFIED.value, "silpo", ts, 4
                            )
                    else:
                        kcal = parse_float_ua(sval)
                        if kcal is not None:
                            nutrients[("energy_kcal", basis)] = NutrientValue(
                                "energy_kcal", kcal, "kcal", basis, TrustStatus.UNVERIFIED.value, "silpo", ts, 4
                            )
                            nutrients[("energy_kj", basis)] = NutrientValue(
                                "energy_kj", kcal_to_kj(kcal), "kJ", basis, TrustStatus.CALCULATED.value, "silpo", ts, 4
                            )
                elif akey in ("proteins", "protein"):
                    fv = parse_float_ua(val)
                    if fv is not None:
                        nutrients[("proteins", basis)] = NutrientValue("proteins", fv, "g", basis, TrustStatus.UNVERIFIED.value, "silpo", ts, 4)
                elif akey in ("fats", "fat"):
                    fv = parse_float_ua(val)
                    if fv is not None:
                        nutrients[("fat", basis)] = NutrientValue("fat", fv, "g", basis, TrustStatus.UNVERIFIED.value, "silpo", ts, 4)
                elif akey in ("saturated_fats", "saturatedfat", "saturated_fat"):
                    fv = parse_float_ua(val)
                    if fv is not None:
                        nutrients[("saturated_fat", basis)] = NutrientValue("saturated_fat", fv, "g", basis, TrustStatus.UNVERIFIED.value, "silpo", ts, 4)
                elif akey in ("carbohydrates", "carbs"):
                    fv = parse_float_ua(val)
                    if fv is not None:
                        nutrients[("carbohydrates", basis)] = NutrientValue("carbohydrates", fv, "g", basis, TrustStatus.UNVERIFIED.value, "silpo", ts, 4)
                elif akey in ("sugar", "sugars"):
                    fv = parse_float_ua(val)
                    if fv is not None:
                        nutrients[("sugars", basis)] = NutrientValue("sugars", fv, "g", basis, TrustStatus.UNVERIFIED.value, "silpo", ts, 4)
                elif akey == "salt":
                    fv = parse_float_ua(val)
                    if fv is not None:
                        nutrients[("salt", basis)] = NutrientValue("salt", fv, "g", basis, TrustStatus.UNVERIFIED.value, "silpo", ts, 4)
                        nutrients[("sodium", basis)] = NutrientValue("sodium", salt_g_to_sodium_mg(fv), "mg", basis, TrustStatus.CALCULATED.value, "silpo", ts, 4)

    # Check if JSON-LD explicitly provides a verified GTIN (never use mpn/sku as GTIN!)
    barcodes = []
    for gtin_key in ("gtin13", "gtin14", "gtin12", "gtin8", "gtin"):
        bc = classify_and_validate_barcode(ld_product.get(gtin_key), source_code="silpo")
        if bc:
            barcodes.append(bc)

    # Detect allergens ONLY from explicit allergen field or explicit ingredients list
    allergens_contains: list[str] = []
    detect_src = f"{allergens_text} {ingredients_uk or ''}".lower()
    if detect_src.strip():
        for code, kws in _ALLERGEN_KEYWORDS_UK.items():
            if any(kw in detect_src for kw in kws):
                allergens_contains.append(code)

    ext_id = str(ld_product.get("mpn") or xproduct.get("id") or slugify(name_uk))
    cats: list[tuple[str, str, str | None]] = []
    if len(breadcrumbs) >= 2:
        cat_name = breadcrumbs[1]
        cats.append((slugify(cat_name), cat_name, None))

    return ProductRecord(
        slug=f"silpo-{ext_id}",
        product_kind="packaged",
        name_uk=name_uk,
        brand=brand,
        manufacturer=manufacturer,
        categories=cats,
        country_of_origin=country,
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
        allergens_contains=sorted(set(allergens_contains)),
        primary_source_code="silpo",
        source_records=[
            SourceRecord(
                source_code="silpo",
                external_id=ext_id,
                source_url=source_url or ld_product.get("url"),
                fetched_at=ts,
                raw_summary={"sectionSlug": xproduct.get("sectionSlug"), "mpn": ld_product.get("mpn")},
            )
        ],
    )


class SilpoAdapter(BaseSourceAdapter):
    """Silpo (silpo.ua) local_only adapter. Strictly excluded from public APK / GitHub Releases."""

    source_info = SourceInfo(
        code="silpo",
        name="Сільпо (silpo.ua — local_only)",
        homepage_url="https://silpo.ua/",
        license_code="PROPRIETARY_NO_REDISTRIBUTION",
        distribution_scope="local_only",
        default_trust_rank=4,
        notes="robots.txt allows /product/*; xProduct + JSON-LD available. Redistribution NOT permitted without written permission.",
    )
    enabled_by_default = False

    def __init__(self, http_config: PoliteHttpConfig | None = None) -> None:
        self.http = PoliteHttpClient(http_config or PoliteHttpConfig(rate_limit_sec=2.0))

    def discover(self, data_dir: Path, limit: int | None = 20) -> list[str]:
        status, body, _ = self.http.get_bytes(SILPO_SITEMAP_INDEX)
        if status != 200 or not body:
            return []
        ns = {"s": "http://www.sitemaps.org/schemas/sitemap/0.9"}
        root = ET.fromstring(body)
        sub_sitemaps = [
            el.text for el in root.findall(".//s:loc", ns)
            if el.text and any(k in el.text for k in _FOOD_SITEMAP_KEYWORDS)
        ]
        product_urls: list[str] = []
        for sm_url in sub_sitemaps:
            st, sm_body, _ = self.http.get_bytes(sm_url)
            if st != 200 or not sm_body:
                continue
            sm_root = ET.fromstring(sm_body)
            for loc in sm_root.findall(".//s:loc", ns):
                if loc.text and "/product/" in loc.text:
                    product_urls.append(loc.text)
                    if limit and len(product_urls) >= limit:
                        return product_urls
        return product_urls

    def fetch(self, data_dir: Path, *, limit: int | None = 10, resume: bool = True) -> list[Path]:
        out_dir = data_dir / "local_only" / "silpo"
        out_dir.mkdir(parents=True, exist_ok=True)
        cp = CheckpointStore(out_dir / "checkpoint.json")
        if resume:
            cp.load()
        urls = self.discover(data_dir, limit=limit)
        saved: list[Path] = []
        for url in urls:
            key = url.rstrip("/").split("/")[-1]
            fpath = out_dir / f"{key}.html"
            if resume and key in cp.processed_ids and fpath.exists():
                saved.append(fpath)
                continue
            status, body, _ = self.http.get_bytes(url)
            if status == 200 and body:
                fpath.write_bytes(body)
                cp.mark(key)
                cp.save()
                saved.append(fpath)
        return saved

    def parse(self, raw_paths: list[Path], *, limit: int | None = None) -> Iterator[ProductRecord]:
        yielded = 0
        for path in raw_paths:
            if not path.exists():
                continue
            rec = parse_silpo_html(path.read_text(encoding="utf-8", errors="replace"), source_url=None)
            if rec is not None:
                yield rec
                yielded += 1
                if limit is not None and yielded >= limit:
                    return
