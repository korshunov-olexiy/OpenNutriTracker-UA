from __future__ import annotations

import json
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

from fooddb.models import (
    NutrientValue,
    PortionRecord,
    ProductRecord,
    SourceInfo,
    SourceRecord,
    TrustStatus,
)
from fooddb.normalization.text import normalize_name, normalize_uk_search_text, slugify
from fooddb.normalization.units import convert_mass, kcal_to_kj, parse_float_ua, sodium_mg_to_salt_g
from fooddb.sources.base import BaseSourceAdapter, PoliteHttpClient, PoliteHttpConfig

USDA_SR_LEGACY_URL = (
    "https://fdc.nal.usda.gov/fdc-datasets/FoodData_Central_sr_legacy_food_json_2018-04.zip"
)
USDA_FOUNDATION_URL = (
    "https://fdc.nal.usda.gov/fdc-datasets/FoodData_Central_foundation_food_json_2025-04-24.zip"
)

# USDA nutrient number / ID -> (UAFoodDB nutrient_code, target_unit)
# Carefully mapped to preserve exact units (g, mg, ug, kcal, kJ).
USDA_NUTRIENT_MAP: dict[str, tuple[str, str]] = {
    "208": ("energy_kcal", "kcal"),
    "957": ("energy_kcal", "kcal"),  # Atwater General
    "958": ("energy_kcal", "kcal"),  # Atwater Specific (preferred when present)
    "268": ("energy_kj", "kJ"),
    "203": ("proteins", "g"),
    "204": ("fat", "g"),
    "606": ("saturated_fat", "g"),
    "645": ("monounsaturated_fat", "g"),
    "646": ("polyunsaturated_fat", "g"),
    "605": ("trans_fat", "g"),
    "205": ("carbohydrates", "g"),
    "269": ("sugars", "g"),
    "269.3": ("sugars", "g"),
    "539": ("added_sugars", "g"),
    "291": ("fiber", "g"),
    "209": ("starch", "g"),
    "307": ("sodium", "mg"),
    "601": ("cholesterol", "mg"),
    "255": ("water", "g"),
    "221": ("alcohol", "g"),
    # Minerals (mg or ug)
    "301": ("calcium", "mg"),
    "303": ("iron", "mg"),
    "304": ("magnesium", "mg"),
    "305": ("phosphorus", "mg"),
    "306": ("potassium", "mg"),
    "309": ("zinc", "mg"),
    "317": ("selenium", "ug"),
    # Vitamins
    "320": ("vitamin_a", "ug"),
    "401": ("vitamin_c", "mg"),
    "328": ("vitamin_d", "ug"),
    "323": ("vitamin_e", "mg"),
    "430": ("vitamin_k", "ug"),
    "404": ("vitamin_b1", "mg"),
    "405": ("vitamin_b2", "mg"),
    "406": ("niacin", "mg"),
    "415": ("vitamin_b6", "mg"),
    "417": ("folate", "ug"),
    "418": ("vitamin_b12", "ug"),
}

_ENERGY_PRIORITY = {"958": 3, "957": 2, "208": 1}

_STATE_PATTERNS: list[tuple[str, str]] = [
    ("raw", "raw"),
    ("boiled", "boiled"),
    ("simmered", "boiled"),
    ("cooked", "boiled"),
    ("poached", "boiled"),
    ("fried", "fried"),
    ("pan-fried", "fried"),
    ("roasted", "baked"),
    ("baked", "baked"),
    ("broiled", "baked"),
    ("grilled", "baked"),
    ("steamed", "steamed"),
    ("dried", "dried"),
    ("dehydrated", "dried"),
    ("smoked", "smoked"),
    ("canned", "canned"),
    ("frozen", "frozen"),
]

_PORTION_UNIT_TRANSLATIONS_UK: dict[str, tuple[str, str]] = {
    "cup": ("склянка", "cup"),
    "tbsp": ("ст. ложка", "tbsp"),
    "tablespoon": ("ст. ложка", "tbsp"),
    "tsp": ("ч. ложка", "tsp"),
    "teaspoon": ("ч. ложка", "tsp"),
    "slice": ("скибка", "slice"),
    "piece": ("шт.", "piece"),
    "large": ("великий шт.", "piece"),
    "medium": ("середній шт.", "piece"),
    "small": ("малий шт.", "piece"),
    "fruit": ("шт.", "piece"),
    "egg": ("яйце", "piece"),
    "serving": ("порція", "serving"),
    "oz": ("унція", "serving"),
}


def detect_preparation_state(description: str) -> str:
    low = description.lower()
    for token, state in _STATE_PATTERNS:
        if token in low:
            return state
    return "unknown"


class UsdaFdcAdapter(BaseSourceAdapter):
    """USDA FoodData Central (SR Legacy & Foundation Foods, CC0 1.0) bulk ZIP adapter."""

    def __init__(
        self,
        dataset: str = "sr_legacy",
        dictionary_path: Path | None = None,
        http_config: PoliteHttpConfig | None = None,
    ) -> None:
        self.dataset = dataset
        self.url = USDA_FOUNDATION_URL if dataset == "foundation" else USDA_SR_LEGACY_URL
        self.filename = (
            "FoodData_Central_foundation_food_json.zip"
            if dataset == "foundation"
            else "FoodData_Central_sr_legacy_food_json.zip"
        )
        self.source_info = SourceInfo(
            code=f"usda_{dataset}",
            name=f"USDA FoodData Central ({dataset.replace('_', ' ').title()})",
            homepage_url="https://fdc.nal.usda.gov/",
            license_code="CC0-1.0",
            distribution_scope="public",
            default_trust_rank=5,
            notes="Official USDA FoodData Central analytical/reference food dataset (CC0 1.0 Public Domain).",
        )
        self.http = PoliteHttpClient(http_config or PoliteHttpConfig(rate_limit_sec=0.5))
        self.dictionary_by_fdc_id: dict[str, dict[str, Any]] = {}
        self.dictionary_by_desc: dict[str, dict[str, Any]] = {}
        if dictionary_path and dictionary_path.exists():
            self._load_dictionary(dictionary_path)

    def _load_dictionary(self, path: Path) -> None:
        data = json.loads(path.read_text(encoding="utf-8"))
        for entry in data.get("entries", []):
            if entry.get("fdc_id") is not None:
                self.dictionary_by_fdc_id[str(entry["fdc_id"])] = entry
            if entry.get("en_match"):
                self.dictionary_by_desc[entry["en_match"].strip().lower()] = entry

    def discover(self, data_dir: Path, limit: int | None = None) -> list[str]:
        return [self.url]

    def fetch(self, data_dir: Path, *, limit: int | None = None, resume: bool = True) -> list[Path]:
        dest = data_dir / "usda" / self.filename
        if resume and dest.exists() and dest.stat().st_size > 100_000:
            return [dest]
        self.http.download_file(self.url, dest)
        return [dest]

    def _match_uk_entry(self, fdc_id: str, description: str) -> dict[str, Any] | None:
        if fdc_id in self.dictionary_by_fdc_id:
            return self.dictionary_by_fdc_id[fdc_id]
        low = description.strip().lower()
        if low in self.dictionary_by_desc:
            return self.dictionary_by_desc[low]
        for pattern, entry in self.dictionary_by_desc.items():
            if pattern in low:
                return entry
        return None

    def _convert_nutrient_unit(self, value: float, raw_unit: str, target_unit: str) -> float | None:
        ru = raw_unit.strip().lower().replace("µ", "u").replace("μ", "u")
        tu = target_unit.strip().lower()
        if ru == tu:
            return round(value, 4)
        if tu in ("g", "mg", "ug") and ru in ("g", "mg", "ug", "kg", "mcg"):
            return round(convert_mass(value, ru, tu), 4)
        if ru == "kcal" and tu == "kj":
            return kcal_to_kj(value)
        if ru == "kj" and tu == "kcal":
            return round(value / 4.184, 2)
        return None

    def _parse_food_dict(self, item: dict[str, Any], fetched_at: str) -> ProductRecord | None:
        fdc_id = str(item.get("fdcId", "")).strip()
        desc = normalize_name(str(item.get("description", "")))
        if not fdc_id or not desc:
            return None

        uk_entry = self._match_uk_entry(fdc_id, desc)
        name_uk = uk_entry["name_uk"] if uk_entry else None
        prep_state = (
            uk_entry.get("state")
            if uk_entry and uk_entry.get("state")
            else detect_preparation_state(desc)
        )
        slug = uk_entry["slug"] if uk_entry and uk_entry.get("slug") else f"usda-{self.dataset}-{fdc_id}"

        nutrients: dict[tuple[str, str], NutrientValue] = {}
        energy_kcal_rank = -1
        for fn in item.get("foodNutrients", []):
            nut = fn.get("nutrient") or {}
            num = str(nut.get("number") or "").strip()
            raw_unit = str(nut.get("unitName") or "").strip()
            amount = parse_float_ua(fn.get("amount"))
            if amount is None:
                continue
            mapping = USDA_NUTRIENT_MAP.get(num)
            if not mapping:
                continue
            code, target_unit = mapping
            converted = self._convert_nutrient_unit(amount, raw_unit, target_unit)
            if converted is None:
                continue
            if code == "energy_kcal":
                prio = _ENERGY_PRIORITY.get(num, 0)
                if prio <= energy_kcal_rank:
                    continue
                energy_kcal_rank = prio
            nutrients[(code, "per_100g")] = NutrientValue(
                nutrient_code=code,
                value=converted,
                unit=target_unit,
                basis="per_100g",
                data_status=TrustStatus.REFERENCE.value,
                source_code=self.source_info.code,
                verified_at=fetched_at,
                trust_rank=self.source_info.default_trust_rank,
            )

        # Derive kJ if only kcal is present; derive salt if sodium is present
        kcal_nv = nutrients.get(("energy_kcal", "per_100g"))
        if kcal_nv and kcal_nv.value is not None and ("energy_kj", "per_100g") not in nutrients:
            nutrients[("energy_kj", "per_100g")] = NutrientValue(
                nutrient_code="energy_kj",
                value=kcal_to_kj(kcal_nv.value),
                unit="kJ",
                basis="per_100g",
                data_status=TrustStatus.CALCULATED.value,
                source_code=self.source_info.code,
                verified_at=fetched_at,
                trust_rank=self.source_info.default_trust_rank,
            )
        sod_nv = nutrients.get(("sodium", "per_100g"))
        if sod_nv and sod_nv.value is not None and ("salt", "per_100g") not in nutrients:
            nutrients[("salt", "per_100g")] = NutrientValue(
                nutrient_code="salt",
                value=sodium_mg_to_salt_g(sod_nv.value),
                unit="g",
                basis="per_100g",
                data_status=TrustStatus.CALCULATED.value,
                source_code=self.source_info.code,
                verified_at=fetched_at,
                trust_rank=self.source_info.default_trust_rank,
            )

        # Parse household portions
        portions: list[PortionRecord] = []
        for fp in item.get("foodPortions", []):
            gw = parse_float_ua(fp.get("gramWeight"))
            if gw is None or gw <= 0:
                continue
            qty = parse_float_ua(fp.get("amount")) or 1.0
            mod = str(fp.get("modifier") or "").strip()
            mu = fp.get("measureUnit") or {}
            mu_name = str(mu.get("name") or "").strip()
            if mu_name.lower() == "undetermined":
                mu_name = ""
            en_label = " ".join(p for p in (str(int(qty) if qty.is_integer() else qty), mu_name, mod) if p).strip()
            unit_key = (mu_name or mod).lower().split(",")[0].strip()
            uk_label_unit, unit_type = _PORTION_UNIT_TRANSLATIONS_UK.get(unit_key, ("порція", "serving"))
            qty_str = str(int(qty)) if qty.is_integer() else f"{qty:g}"
            label_uk = f"{qty_str} {uk_label_unit} ({gw:g} г)"
            portions.append(
                PortionRecord(
                    label_uk=label_uk,
                    label_en=en_label or f"{gw:g} g",
                    unit_type=unit_type,
                    quantity=qty,
                    gram_weight=round(gw, 2),
                    is_default=len(portions) == 0,
                    source_code=self.source_info.code,
                )
            )

        cat_obj = item.get("foodCategory") or {}
        cat_en = str(cat_obj.get("description") or "Basic Foods").strip()
        cat_uk = uk_entry.get("category_uk", cat_en) if uk_entry else cat_en
        cat_slug = slugify(cat_en)

        aliases: list[tuple[str, str]] = []
        if uk_entry:
            for al in uk_entry.get("aliases", []):
                aliases.append((al, "synonym"))

        return ProductRecord(
            slug=slug,
            product_kind="basic",
            name_uk=name_uk,
            name_orig=desc,
            lang_orig="en",
            aliases=aliases,
            categories=[(cat_slug, cat_uk, cat_en)],
            preparation_state=prep_state,
            default_basis="per_100g",
            trust_status=TrustStatus.REFERENCE.value,
            trust_rank=self.source_info.default_trust_rank,
            ua_relevance_score=9.0 if uk_entry else 3.0,
            verified_at=fetched_at,
            nutrients=nutrients,
            portions=portions,
            primary_source_code=self.source_info.code,
            source_records=[
                SourceRecord(
                    source_code=self.source_info.code,
                    external_id=fdc_id,
                    source_url=f"https://fdc.nal.usda.gov/food-details/{fdc_id}/nutrients",
                    fetched_at=fetched_at,
                    raw_summary={"description": desc, "dataType": item.get("dataType")},
                )
            ],
        )

    def parse(
        self,
        raw_paths: list[Path],
        *,
        limit: int | None = None,
        only_uk_mapped: bool = False,
    ) -> Iterator[ProductRecord]:
        fetched_at = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        yielded = 0

        for path in raw_paths:
            if not path.exists():
                continue
            raw_docs: list[dict[str, Any]] = []
            if path.suffix.lower() == ".zip":
                with zipfile.ZipFile(path, "r") as zf:
                    json_names = [n for n in zf.namelist() if n.lower().endswith(".json")]
                    for jn in json_names:
                        with zf.open(jn) as fh:
                            payload = json.load(fh)
                            if isinstance(payload, dict):
                                for v in payload.values():
                                    if isinstance(v, list):
                                        raw_docs.extend(v)
                            elif isinstance(payload, list):
                                raw_docs.extend(payload)
            else:
                payload = json.loads(path.read_text(encoding="utf-8"))
                if isinstance(payload, dict):
                    for v in payload.values():
                        if isinstance(v, list):
                            raw_docs.extend(v)
                elif isinstance(payload, list):
                    raw_docs.extend(payload)

            for item in raw_docs:
                if not isinstance(item, dict):
                    continue
                rec = self._parse_food_dict(item, fetched_at)
                if rec is None:
                    continue
                if only_uk_mapped and not rec.name_uk:
                    continue
                # Ensure clean normalized alias for search
                if rec.name_uk and rec.name_orig and normalize_uk_search_text(rec.name_uk) != normalize_uk_search_text(rec.name_orig):
                    pass
                yield rec
                yielded += 1
                if limit is not None and yielded >= limit:
                    return
