from __future__ import annotations

import gzip
import json
import os
import re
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
    sodium_mg_to_salt_g,
)
from fooddb.sources.base import BaseSourceAdapter

OFF_PARQUET_URL = (
    "https://huggingface.co/datasets/openfoodfacts/product-database/resolve/main/food.parquet"
)

# Ukrainian brand hints (secondary relevance boost, NOT exclusive filter)
UA_KNOWN_BRANDS = {
    "яготинське", "галичина", "ферма", "молокія", "простонаше", "селянське",
    "олейна", "щедрий дар", "чумак", "торчин", "руна", "вереc", "верес",
    "рошен", "roshen", "авк", "світоч", "конті", "хуторок", "жменька",
    "сквирянка", "київхліб", "рудь", "ласунка", "три ведмеді", "наша ряба",
    "глобино", "м'ясна гільдія", "бащинський", "моршинська", "миргородська",
    "оболонь", "живчик", "сандора", "садочок", "наш сік", "біола",
    "премія", "повна чаша", "своя лінія", "розумний вибір", "de luxe",
    "козуб", "добродія", "ярмарок", "богумила",
}

_CYRILLIC_UK_CHARS = set("іїєґІЇЄҐ")
_ADDITIVE_RE = re.compile(r"(?:en:)?(e\d{3,4}[a-z]?)", re.IGNORECASE)

_OFF_ALLERGEN_MAP: dict[str, str] = {
    "en:milk": "milk",
    "en:gluten": "gluten",
    "en:eggs": "eggs",
    "en:soybeans": "soybeans",
    "en:nuts": "tree_nuts",
    "en:peanuts": "peanuts",
    "en:fish": "fish",
    "en:crustaceans": "crustaceans",
    "en:molluscs": "molluscs",
    "en:celery": "celery",
    "en:mustard": "mustard",
    "en:sesame-seeds": "sesame",
    "en:sulphur-dioxide-and-sulphites": "sulphites",
    "en:lupin": "lupin",
}

# OFF nutriments keys -> (UAFoodDB code, target_unit, multiply_from_off_unit)
# Note: OFF stores minerals/vitamins in grams per 100g!
_OFF_NUTRIENT_MAP: list[tuple[str, str, str, float]] = [
    ("energy-kcal_100g", "energy_kcal", "kcal", 1.0),
    ("energy-kj_100g", "energy_kj", "kJ", 1.0),
    ("proteins_100g", "proteins", "g", 1.0),
    ("fat_100g", "fat", "g", 1.0),
    ("saturated-fat_100g", "saturated_fat", "g", 1.0),
    ("monounsaturated-fat_100g", "monounsaturated_fat", "g", 1.0),
    ("polyunsaturated-fat_100g", "polyunsaturated_fat", "g", 1.0),
    ("trans-fat_100g", "trans_fat", "g", 1.0),
    ("carbohydrates_100g", "carbohydrates", "g", 1.0),
    ("sugars_100g", "sugars", "g", 1.0),
    ("added-sugars_100g", "added_sugars", "g", 1.0),
    ("fiber_100g", "fiber", "g", 1.0),
    ("starch_100g", "starch", "g", 1.0),
    ("salt_100g", "salt", "g", 1.0),
    ("sodium_100g", "sodium", "mg", 1000.0),
    ("cholesterol_100g", "cholesterol", "mg", 1000.0),
    ("alcohol_100g", "alcohol", "g", 1.0),
    ("polyols_100g", "polyols", "g", 1.0),
    ("calcium_100g", "calcium", "mg", 1000.0),
    ("iron_100g", "iron", "mg", 1000.0),
    ("magnesium_100g", "magnesium", "mg", 1000.0),
    ("phosphorus_100g", "phosphorus", "mg", 1000.0),
    ("potassium_100g", "potassium", "mg", 1000.0),
    ("zinc_100g", "zinc", "mg", 1000.0),
    ("vitamin-a_100g", "vitamin_a", "ug", 1_000_000.0),
    ("vitamin-c_100g", "vitamin_c", "mg", 1000.0),
    ("vitamin-d_100g", "vitamin_d", "ug", 1_000_000.0),
    ("vitamin-b6_100g", "vitamin_b6", "mg", 1000.0),
    ("vitamin-b12_100g", "vitamin_b12", "ug", 1_000_000.0),
    ("vitamin-pp_100g", "niacin", "mg", 1000.0),
]


def _pick_localized_text(val: Any, lang: str = "uk") -> str | None:
    """Handle both flat OFF JSON (`product_name_uk`) and HuggingFace Parquet list-of-dicts (`[{lang, text}]`)."""
    if val is None:
        return None
    if isinstance(val, str):
        cleaned = normalize_name(val)
        return cleaned or None
    if isinstance(val, list):
        # Parquet format: [{"lang": "uk", "text": "..."}, {"lang": "main", "text": "..."}]
        by_lang: dict[str, str] = {}
        for entry in val:
            if isinstance(entry, dict) and entry.get("lang") and entry.get("text"):
                by_lang[str(entry["lang"]).lower()] = normalize_name(str(entry["text"]))
        if lang in by_lang and by_lang[lang]:
            return by_lang[lang]
        for fallback in ("main", "en"):
            if fallback in by_lang and by_lang[fallback]:
                return by_lang[fallback]
    return None


def is_ukrainian_market_product(raw: dict[str, Any]) -> tuple[bool, float]:
    """Evaluate whether an OFF product is relevant to the Ukrainian market.
    482 prefix is treated ONLY as a secondary signal, never proof of UA origin or sale."""
    score = 0.0
    countries = [str(c).lower() for c in (raw.get("countries_tags") or [])]
    sold_in_ua = any(c in ("en:ukraine", "uk:ukraine", "ua", "ukraine") for c in countries)
    if sold_in_ua:
        score += 10.0

    name_uk = raw.get("product_name_uk") or _pick_localized_text(raw.get("product_name"), "uk")
    if raw.get("product_name_uk") or (
        isinstance(raw.get("product_name"), list)
        and any(isinstance(x, dict) and x.get("lang") == "uk" and x.get("text") for x in raw["product_name"])
    ):
        score += 6.0

    ing_uk = raw.get("ingredients_text_uk") or (
        _pick_localized_text(raw.get("ingredients_text"), "uk")
        if isinstance(raw.get("ingredients_text"), list)
        and any(isinstance(x, dict) and x.get("lang") == "uk" for x in raw["ingredients_text"])
        else None
    )
    if ing_uk:
        score += 4.0

    # Ukrainian-specific Cyrillic letters (і, ї, є, ґ) in name or ingredients
    sample_text = f"{name_uk or ''} {ing_uk or ''}"
    if any(ch in _CYRILLIC_UK_CHARS for ch in sample_text):
        score += 3.0

    brands_raw = str(raw.get("brands") or "").lower()
    if any(b in brands_raw for b in UA_KNOWN_BRANDS):
        score += 4.0

    # GS1 prefix 482 is ONLY a weak secondary signal (+2.0), never sufficient alone without UA signals
    code = str(raw.get("code") or "").strip()
    if code.startswith("482") and len(code) == 13:
        score += 2.0

    # Accept if sold in Ukraine OR strong Ukrainian language/brand evidence (score >= 4.0)
    return (sold_in_ua or score >= 4.0), score


def extract_ukraine_from_parquet(
    parquet_source: str | Path,
    output_jsonl_gz: Path,
    *,
    limit: int | None = None,
) -> int:
    """Stream-filter Open Food Facts Parquet (local or HTTPS with HTTP range requests) via DuckDB.
    Introspects the Parquet schema dynamically and never loads the full 7.9 GB dataset into RAM."""
    import duckdb  # Optional heavy dependency installed in CI / parquet extra

    output_jsonl_gz.parent.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect(":memory:")
    src_raw = str(parquet_source)
    if src_raw.startswith(("http://", "https://")):
        con.execute("INSTALL httpfs; LOAD httpfs;")
    con.execute("SET threads=4;")

    src_str = src_raw.replace("'", "''")
    schema_rows = con.execute(f"DESCRIBE SELECT * FROM read_parquet('{src_str}')").fetchall()
    available_cols = {row[0]: row[1] for row in schema_rows}

    desired_cols = [
        "code",
        "product_name",
        "brands",
        "countries_tags",
        "categories_tags",
        "quantity",
        "serving_size",
        "serving_quantity",
        "ingredients_text",
        "allergens_tags",
        "traces_tags",
        "additives_tags",
        "nutriments",
        "origins_tags",
        "last_modified_t",
        "completeness",
    ]
    select_cols = [c for c in desired_cols if c in available_cols]
    if "code" not in select_cols:
        raise RuntimeError(f"Unexpected OFF Parquet schema: missing 'code' column. Found: {sorted(available_cols)[:20]}")

    where_clauses: list[str] = []
    if "countries_tags" in available_cols:
        where_clauses.append("list_contains(countries_tags, 'en:ukraine')")
        where_clauses.append("list_contains(countries_tags, 'uk:ukraine')")
    if "product_name" in available_cols and "STRUCT" in str(available_cols["product_name"]).upper():
        where_clauses.append("list_has_any(list_transform(product_name, lambda x: x.lang), ['uk'])")
    if "ingredients_text" in available_cols and "STRUCT" in str(available_cols["ingredients_text"]).upper():
        where_clauses.append("list_has_any(list_transform(ingredients_text, lambda x: x.lang), ['uk'])")
    # Also pre-filter 482 GS1 prefix; Python is_ukrainian_market_product() still requires
    # secondary UA signals (brand, Cyrillic/UA text, or en:ukraine) so non-UA noise is rejected.
    where_clauses.append("starts_with(code, '482')")

    limit_clause = f"LIMIT {int(limit)}" if limit else ""
    query = f"""
        SELECT {", ".join(select_cols)}
        FROM read_parquet('{src_str}')
        WHERE code IS NOT NULL
          AND ({" OR ".join(where_clauses)})
        {limit_clause}
    """

    cur = con.execute(query)
    cols = [d[0] for d in cur.description]
    written = 0
    with gzip.open(output_jsonl_gz, "wt", encoding="utf-8") as fh:
        while True:
            batch = cur.fetchmany(2000)
            if not batch:
                break
            for row in batch:
                doc = dict(zip(cols, row))
                fh.write(json.dumps(doc, ensure_ascii=False, default=str) + "\n")
                written += 1
    con.close()
    return written


class OpenFoodFactsAdapter(BaseSourceAdapter):
    """Open Food Facts bulk export adapter (Parquet via DuckDB or JSONL/JSONL.gz, ODbL-1.0)."""

    source_info = SourceInfo(
        code="openfoodfacts",
        name="Open Food Facts",
        homepage_url="https://world.openfoodfacts.org/",
        license_code="ODbL-1.0",
        distribution_scope="public",
        default_trust_rank=3,
        notes="Open Food Facts bulk product database (ODbL 1.0 / DbCL 1.0), filtered for Ukrainian market.",
    )

    def __init__(self, parquet_url: str | None = None, *, supplement: Path | None = None) -> None:
        self.supplement = supplement
        self.parquet_url = parquet_url or os.environ.get("OFF_PARQUET_PATH") or OFF_PARQUET_URL

    def discover(self, data_dir: Path, limit: int | None = None) -> list[str]:
        return [self.parquet_url]

    def fetch(self, data_dir: Path, *, limit: int | None = None, resume: bool = True) -> list[Path]:
        out_path = data_dir / "off" / "off_ukraine.jsonl.gz"
        if resume and out_path.exists() and out_path.stat().st_size > 1000:
            return [out_path]
        extract_ukraine_from_parquet(self.parquet_url, out_path, limit=limit)
        return [out_path]

    def _extract_nutriments(
        self,
        raw: dict[str, Any],
        verified_at: str,
        trust_rank: int,
        data_status: str,
    ) -> dict[tuple[str, str], NutrientValue]:
        out: dict[tuple[str, str], NutrientValue] = {}
        nutriments = raw.get("nutriments")
        if not nutriments:
            return out

        # Handle both classic OFF dict AND Parquet list-of-structs [{name, 100g, unit, ...}]
        flat: dict[str, float] = {}
        if isinstance(nutriments, dict):
            for k, v in nutriments.items():
                fv = parse_float_ua(v)
                if fv is not None:
                    flat[k] = fv
        elif isinstance(nutriments, list):
            for item in nutriments:
                if not isinstance(item, dict):
                    continue
                name = str(item.get("name") or "").strip().lower()
                val_100g = parse_float_ua(item.get("100g"))
                if name and val_100g is not None:
                    flat[f"{name}_100g"] = val_100g

        for off_key, code, target_unit, mult in _OFF_NUTRIENT_MAP:
            val = flat.get(off_key)
            if val is None:
                continue
            out[(code, "per_100g")] = NutrientValue(
                nutrient_code=code,
                value=round(val * mult, 4),
                unit=target_unit,
                basis="per_100g",
                data_status=data_status,
                source_code=self.source_info.code,
                verified_at=verified_at,
                trust_rank=trust_rank,
            )

        # Energy kJ <-> kcal fallback
        if ("energy_kcal", "per_100g") not in out and ("energy_kj", "per_100g") in out:
            kj = out[("energy_kj", "per_100g")].value
            if kj is not None:
                out[("energy_kcal", "per_100g")] = NutrientValue(
                    nutrient_code="energy_kcal",
                    value=kj_to_kcal(kj),
                    unit="kcal",
                    basis="per_100g",
                    data_status=TrustStatus.CALCULATED.value,
                    source_code=self.source_info.code,
                    verified_at=verified_at,
                    trust_rank=trust_rank,
                )
        elif ("energy_kj", "per_100g") not in out and ("energy_kcal", "per_100g") in out:
            kcal = out[("energy_kcal", "per_100g")].value
            if kcal is not None:
                out[("energy_kj", "per_100g")] = NutrientValue(
                    nutrient_code="energy_kj",
                    value=kcal_to_kj(kcal),
                    unit="kJ",
                    basis="per_100g",
                    data_status=TrustStatus.CALCULATED.value,
                    source_code=self.source_info.code,
                    verified_at=verified_at,
                    trust_rank=trust_rank,
                )

        # Salt <-> sodium derivation
        if ("sodium", "per_100g") not in out and ("salt", "per_100g") in out:
            salt = out[("salt", "per_100g")].value
            if salt is not None:
                out[("sodium", "per_100g")] = NutrientValue(
                    nutrient_code="sodium",
                    value=salt_g_to_sodium_mg(salt),
                    unit="mg",
                    basis="per_100g",
                    data_status=TrustStatus.CALCULATED.value,
                    source_code=self.source_info.code,
                    verified_at=verified_at,
                    trust_rank=trust_rank,
                )
        elif ("salt", "per_100g") not in out and ("sodium", "per_100g") in out:
            sod = out[("sodium", "per_100g")].value
            if sod is not None:
                out[("salt", "per_100g")] = NutrientValue(
                    nutrient_code="salt",
                    value=sodium_mg_to_salt_g(sod),
                    unit="g",
                    basis="per_100g",
                    data_status=TrustStatus.CALCULATED.value,
                    source_code=self.source_info.code,
                    verified_at=verified_at,
                    trust_rank=trust_rank,
                )

        return out

    def parse_record(self, raw: dict[str, Any]) -> ProductRecord | None:
        is_ua, ua_score = is_ukrainian_market_product(raw)
        if not is_ua:
            return None

        code = str(raw.get("code") or "").strip()
        bc = classify_and_validate_barcode(code, source_code=self.source_info.code)

        name_uk = normalize_name(str(raw.get("product_name_uk") or "")) or None
        if not name_uk and isinstance(raw.get("product_name"), list):
            for entry in raw["product_name"]:
                if isinstance(entry, dict) and str(entry.get("lang", "")).lower() == "uk" and entry.get("text"):
                    name_uk = normalize_name(str(entry["text"]))
                    break

        name_orig = _pick_localized_text(raw.get("product_name"), "main") or normalize_name(
            str(raw.get("product_name_en") or "")
        ) or None
        if not name_uk and name_orig and any(ch in _CYRILLIC_UK_CHARS for ch in name_orig):
            name_uk = name_orig

        if not name_uk and not name_orig:
            return None

        brand = normalize_brand(str(raw.get("brands") or "").split(",")[0])
        completeness = parse_float_ua(raw.get("completeness")) or 0.0
        # Field completeness is not evidence that someone checked the label.
        trust_status = TrustStatus.UNVERIFIED.value
        trust_rank = 6

        last_mod = raw.get("last_modified_t")
        if isinstance(last_mod, (int, float)) and last_mod > 0:
            verified_at = datetime.fromtimestamp(float(last_mod), tz=timezone.utc).strftime("%Y-%m-%d")
        else:
            verified_at = datetime.now(timezone.utc).strftime("%Y-%m-%d")

        nutrients = self._extract_nutriments(raw, verified_at, trust_rank, trust_status)
        if not nutrients:
            return None

        quantity_text = str(raw.get("quantity") or "")
        net_weight_g, net_volume_ml = parse_weight_or_volume(quantity_text)

        ing_uk = normalize_name(str(raw.get("ingredients_text_uk") or "")) or None
        if not ing_uk and isinstance(raw.get("ingredients_text"), list):
            for entry in raw["ingredients_text"]:
                if isinstance(entry, dict) and str(entry.get("lang", "")).lower() == "uk" and entry.get("text"):
                    ing_uk = normalize_name(str(entry["text"]))
                    break
        ing_orig = _pick_localized_text(raw.get("ingredients_text"), "main")

        allergens_contains = [
            _OFF_ALLERGEN_MAP[t.lower()]
            for t in (raw.get("allergens_tags") or [])
            if str(t).lower() in _OFF_ALLERGEN_MAP
        ]
        allergens_may = [
            _OFF_ALLERGEN_MAP[t.lower()]
            for t in (raw.get("traces_tags") or [])
            if str(t).lower() in _OFF_ALLERGEN_MAP
        ]
        additives: list[str] = []
        for tag in raw.get("additives_tags") or []:
            m = _ADDITIVE_RE.match(str(tag).strip())
            if m:
                additives.append(m.group(1).upper())

        portions: list[PortionRecord] = []
        serv_qty = parse_float_ua(raw.get("serving_quantity"))
        serv_size = normalize_name(str(raw.get("serving_size") or ""))
        if serv_qty and serv_qty > 0:
            portions.append(
                PortionRecord(
                    label_uk=serv_size or f"Порція ({serv_qty:g} г)",
                    label_en=serv_size or f"Serving ({serv_qty:g} g)",
                    unit_type="serving",
                    quantity=1.0,
                    gram_weight=round(serv_qty, 2),
                    is_default=True,
                    source_code=self.source_info.code,
                )
            )

        categories: list[tuple[str, str, str | None]] = []
        for ctag in (raw.get("categories_tags") or [])[:3]:
            c_clean = str(ctag).split(":")[-1].replace("-", " ").strip()
            if c_clean:
                categories.append((slugify(c_clean), c_clean, c_clean))

        countries_sold = [
            str(c).split(":")[-1].upper() for c in (raw.get("countries_tags") or [])
        ]
        origins = raw.get("origins_tags") or []
        country_origin = str(origins[0]).split(":")[-1] if origins else None

        fat_pct = extract_fat_percent(name_uk or name_orig)
        slug_base = f"off-{bc.barcode}" if bc else f"off-{slugify(name_uk or name_orig or code)}"

        return ProductRecord(
            slug=slug_base,
            product_kind="packaged",
            name_uk=name_uk,
            name_orig=name_orig,
            lang_orig=raw.get("lang") or "en",
            brand=brand,
            categories=categories,
            country_of_origin=country_origin,
            countries_sold=countries_sold,
            net_weight_g=net_weight_g,
            net_volume_ml=net_volume_ml,
            default_basis="per_100g",
            preparation_state="ready",
            fat_percent=fat_pct,
            trust_status=trust_status,
            trust_rank=trust_rank,
            ua_relevance_score=ua_score + (2.0 if bc else 0.0),
            verified_at=verified_at,
            barcodes=[bc] if bc else [],
            nutrients=nutrients,
            ingredients_text_uk=ing_uk,
            ingredients_text_orig=ing_orig if ing_orig != ing_uk else None,
            allergens_contains=sorted(set(allergens_contains)),
            allergens_may_contain=sorted(set(allergens_may)),
            additives=sorted(set(additives)),
            portions=portions,
            primary_source_code=self.source_info.code,
            source_records=[
                SourceRecord(
                    source_code=self.source_info.code,
                    external_id=code or slug_base,
                    source_url=f"https://world.openfoodfacts.org/product/{code}" if code else None,
                    fetched_at=verified_at,
                    raw_summary={"completeness": completeness, "brands": brand},
                )
            ],
        )

    def parse(self, raw_paths: list[Path], *, limit: int | None = None) -> Iterator[ProductRecord]:
        # Keep the current bulk record intact when the same GTIN reappears.
        # Never fill missing nutrients or allergens from an older formulation.
        if not self.supplement or not self.supplement.is_file() or limit is not None:
            yield from self._parse_paths(raw_paths, limit=limit)
            return

        missing = {
            rec.barcodes[0].barcode.zfill(14): rec
            for rec in self._parse_paths([self.supplement])
            if rec.barcodes
        }
        for rec in self._parse_paths(raw_paths):
            for bc in rec.barcodes:
                fallback = missing.pop(bc.barcode.zfill(14), None)
                if fallback and not rec.name_uk:
                    rec.name_uk = fallback.name_uk
            yield rec
        yield from missing.values()

    def _parse_paths(self, raw_paths: list[Path], *, limit: int | None = None) -> Iterator[ProductRecord]:
        yielded = 0
        for path in raw_paths:
            if not path.exists():
                continue
            if path.suffix == ".gz":
                opener = lambda p: gzip.open(p, "rt", encoding="utf-8")
            else:
                opener = lambda p: open(p, "r", encoding="utf-8")

            with opener(path) as fh:
                first_char = fh.read(1)
                fh.seek(0)
                if first_char == "[":
                    docs = json.load(fh)
                    for doc in docs:
                        rec = self.parse_record(doc)
                        if rec is not None:
                            yield rec
                            yielded += 1
                            if limit is not None and yielded >= limit:
                                return
                else:
                    for line in fh:
                        line = line.strip()
                        if not line:
                            continue
                        try:
                            doc = json.loads(line)
                        except json.JSONDecodeError:
                            continue
                        rec = self.parse_record(doc)
                        if rec is not None:
                            yield rec
                            yielded += 1
                            if limit is not None and yielded >= limit:
                                return
