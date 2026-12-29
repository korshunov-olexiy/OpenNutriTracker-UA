from __future__ import annotations

import gzip
import hashlib
import json
import shutil
import sqlite3
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from fooddb import SCHEMA_VERSION, __version__
from fooddb.models import LicenseInfo, ProductRecord, SourceInfo
from fooddb.normalization.synonyms import SynonymDictionary
from fooddb.normalization.text import (
    normalize_uk_search_text,
    slugify,
    transliterate_uk_to_lat,
)
from fooddb.sources.base import LICENSES

CANONICAL_NUTRIENTS: list[tuple[str, str, str, str, str]] = [
    ("energy_kcal", "Енергетична цінність (ккал)", "Energy (kcal)", "kcal", "energy"),
    ("energy_kj", "Енергетична цінність (кДж)", "Energy (kJ)", "kJ", "energy"),
    ("proteins", "Білки", "Proteins", "g", "macro"),
    ("fat", "Жири", "Fat", "g", "macro"),
    ("saturated_fat", "Насичені жири", "Saturated fat", "g", "lipid"),
    ("monounsaturated_fat", "Мононенасичені жири", "Monounsaturated fat", "g", "lipid"),
    ("polyunsaturated_fat", "Поліненасичені жири", "Polyunsaturated fat", "g", "lipid"),
    ("trans_fat", "Трансжири", "Trans fat", "g", "lipid"),
    ("carbohydrates", "Вуглеводи", "Carbohydrates", "g", "macro"),
    ("sugars", "Цукри", "Sugars", "g", "macro"),
    ("added_sugars", "Додані цукри", "Added sugars", "g", "macro"),
    ("fiber", "Харчові волокна (клітковина)", "Dietary fiber", "g", "macro"),
    ("starch", "Крохмаль", "Starch", "g", "macro"),
    ("salt", "Сіль", "Salt", "g", "other"),
    ("sodium", "Натрій", "Sodium", "mg", "mineral"),
    ("cholesterol", "Холестерин", "Cholesterol", "mg", "lipid"),
    ("water", "Вода", "Water", "g", "other"),
    ("alcohol", "Алкоголь", "Alcohol", "g", "other"),
    ("polyols", "Поліоли", "Polyols", "g", "other"),
    ("calcium", "Кальцій", "Calcium", "mg", "mineral"),
    ("iron", "Залізо", "Iron", "mg", "mineral"),
    ("magnesium", "Магній", "Magnesium", "mg", "mineral"),
    ("phosphorus", "Фосфор", "Phosphorus", "mg", "mineral"),
    ("potassium", "Калій", "Potassium", "mg", "mineral"),
    ("zinc", "Цинк", "Zinc", "mg", "mineral"),
    ("selenium", "Селен", "Selenium", "ug", "mineral"),
    ("iodine", "Йод", "Iodine", "ug", "mineral"),
    ("vitamin_a", "Вітамін A", "Vitamin A", "ug", "vitamin"),
    ("vitamin_b1", "Вітамін B1 (тіамін)", "Thiamin (B1)", "mg", "vitamin"),
    ("vitamin_b2", "Вітамін B2 (рибофлавін)", "Riboflavin (B2)", "mg", "vitamin"),
    ("niacin", "Вітамін B3 (ніацин)", "Niacin (B3)", "mg", "vitamin"),
    ("vitamin_b6", "Вітамін B6", "Vitamin B6", "mg", "vitamin"),
    ("folate", "Вітамін B9 (фолат)", "Folate (B9)", "ug", "vitamin"),
    ("vitamin_b12", "Вітамін B12", "Vitamin B12", "ug", "vitamin"),
    ("vitamin_c", "Вітамін C", "Vitamin C", "mg", "vitamin"),
    ("vitamin_d", "Вітамін D", "Vitamin D", "ug", "vitamin"),
    ("vitamin_e", "Вітамін E", "Vitamin E", "mg", "vitamin"),
    ("vitamin_k", "Вітамін K", "Vitamin K", "ug", "vitamin"),
]


@dataclass
class BuildStats:
    db_path: Path
    gz_path: Path | None
    manifest_path: Path
    profile: str
    catalog_version: str
    sha256_sqlite: str
    sha256_gz: str | None
    sqlite_size_bytes: int
    gz_size_bytes: int | None
    inserted_products: int
    rejected_count: int = 0
    merged_duplicates: int = 0
    conflicts: int = 0
    rejection_reasons: dict[str, int] = field(default_factory=dict)


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        while chunk := fh.read(1 << 18):
            h.update(chunk)
    return h.hexdigest()


class LicensingViolationError(ValueError):
    """Raised when a local_only / non-redistributable source is passed to a public build."""


class SqliteCatalogBuilder:
    def __init__(
        self,
        *,
        schema_path: Path | None = None,
        synonyms: SynonymDictionary | None = None,
        allergens_path: Path | None = None,
        additives_path: Path | None = None,
        weighted_rules_path: Path | None = None,
    ) -> None:
        self.schema_path = schema_path or (Path(__file__).resolve().parent.parent / "schema.sql")
        self.synonyms = synonyms or SynonymDictionary()
        self.allergens_path = allergens_path
        self.additives_path = additives_path
        self.weighted_rules_path = weighted_rules_path

    def _seed_reference_tables(
        self,
        conn: sqlite3.Connection,
        sources: dict[str, SourceInfo],
    ) -> dict[str, int]:
        # Licenses
        for lic in LICENSES.values():
            conn.execute(
                """INSERT OR REPLACE INTO source_licenses
                   (code, name, spdx_id, url, redistribution_allowed, attribution_text)
                   VALUES (?, ?, ?, ?, ?, ?)""",
                (
                    lic.code,
                    lic.name,
                    lic.spdx_id,
                    lic.url,
                    1 if lic.redistribution_allowed else 0,
                    lic.attribution_text,
                ),
            )

        # Sources
        source_ids: dict[str, int] = {}
        for src in sources.values():
            conn.execute(
                """INSERT OR IGNORE INTO product_sources
                   (code, name, homepage_url, license_code, distribution_scope, default_trust_rank, notes)
                   VALUES (?, ?, ?, ?, ?, ?, ?)""",
                (
                    src.code,
                    src.name,
                    src.homepage_url,
                    src.license_code,
                    src.distribution_scope,
                    src.default_trust_rank,
                    src.notes,
                ),
            )
            row = conn.execute("SELECT id FROM product_sources WHERE code = ?", (src.code,)).fetchone()
            source_ids[src.code] = int(row[0])

        # Canonical nutrients
        conn.executemany(
            """INSERT OR IGNORE INTO nutrients (code, name_uk, name_en, default_unit, nutrient_group)
               VALUES (?, ?, ?, ?, ?)""",
            CANONICAL_NUTRIENTS,
        )

        # Allergens
        if self.allergens_path and self.allergens_path.exists():
            al_data = json.loads(self.allergens_path.read_text(encoding="utf-8"))
            for a in al_data.get("allergens", []):
                conn.execute(
                    "INSERT OR IGNORE INTO allergens (code, name_uk, name_en) VALUES (?, ?, ?)",
                    (a["code"], a["name_uk"], a["name_en"]),
                )

        # Additives (EFSA / WHO neutral reference)
        if self.additives_path and self.additives_path.exists():
            ad_data = json.loads(self.additives_path.read_text(encoding="utf-8"))
            for ad in ad_data.get("additives", []):
                conn.execute(
                    """INSERT OR IGNORE INTO additives
                       (code, name_uk, name_en, functional_class, efsa_status, who_adi, notes_uk, reference_url)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                    (
                        ad["code"],
                        ad["name_uk"],
                        ad["name_en"],
                        ad.get("functional_class"),
                        ad["efsa_status"],
                        ad.get("who_adi"),
                        ad.get("notes_uk"),
                        ad.get("reference_url"),
                    ),
                )

        # Weighted store barcode rules
        if self.weighted_rules_path and self.weighted_rules_path.exists():
            wr_data = json.loads(self.weighted_rules_path.read_text(encoding="utf-8"))
            for r in wr_data.get("rules", []):
                conn.execute(
                    """INSERT OR REPLACE INTO weighted_barcode_rules
                       (store_code, store_name_uk, prefix, barcode_length, plu_start, plu_length,
                        value_type, value_start, value_length, value_divisor, enabled, notes_uk)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                    (
                        r["store_code"],
                        r["store_name_uk"],
                        r["prefix"],
                        int(r.get("barcode_length", 13)),
                        int(r["plu_start"]),
                        int(r["plu_length"]),
                        r["value_type"],
                        int(r["value_start"]),
                        int(r["value_length"]),
                        float(r.get("value_divisor", 1.0)),
                        1 if r.get("enabled", True) else 0,
                        r.get("notes_uk"),
                    ),
                )

        return source_ids

    def build(
        self,
        products: list[ProductRecord],
        sources: dict[str, SourceInfo],
        output_dir: Path,
        *,
        profile: str = "public",
        catalog_version: str | None = None,
        compress: bool = True,
        rejected_count: int = 0,
        merged_duplicates: int = 0,
        conflicts: int = 0,
        rejection_reasons: dict[str, int] | None = None,
        private_base: Path | None = None,
        private_listings: Path | None = None,
    ) -> BuildStats:
        if profile not in ("public", "local_only"):
            raise ValueError(f"Unsupported profile: {profile}")

        if private_listings is not None and (profile != "local_only" or private_base is None):
            raise LicensingViolationError("Retail listings require a private build with a public base")
        if private_base is not None:
            if profile != "local_only":
                raise LicensingViolationError("Only a local_only build may extend a public file")
            verify_sqlite_catalog(private_base, expected_profile="public")

        # HARD LICENSING GATE: Refuse non-redistributable sources in public builds!
        if profile == "public":
            for src in sources.values():
                lic: LicenseInfo = LICENSES[src.license_code]
                if src.distribution_scope != "public" or not lic.redistribution_allowed:
                    raise LicensingViolationError(
                        f"Source '{src.code}' (license={src.license_code}, scope={src.distribution_scope}) "
                        "is prohibited in 'public' profile builds."
                    )
            for prod in products:
                src = sources.get(prod.primary_source_code)
                if src is None or src.distribution_scope != "public" or not LICENSES[src.license_code].redistribution_allowed:
                    raise LicensingViolationError(
                        f"Product '{prod.slug}' from source '{prod.primary_source_code}' "
                        "cannot be exported in 'public' profile."
                    )

        output_dir.mkdir(parents=True, exist_ok=True)
        now_utc = datetime.now(timezone.utc)
        version = catalog_version or now_utc.strftime("%Y.%m.%d")
        db_name = "uafooddb.sqlite" if profile == "public" else "uafooddb_local.sqlite"
        db_path = output_dir / db_name
        tmp_path = output_dir / f".{db_name}.tmp"
        if private_base and private_base.resolve() in {
            output.resolve() for output in (tmp_path, db_path, output_dir / f"{db_name}.gz")
        }:
            raise ValueError("Refusing to overwrite the input catalog")
        if tmp_path.exists():
            tmp_path.unlink()

        conn = sqlite3.connect(tmp_path.resolve().as_uri(), uri=True)
        if private_base:
            # Copy all original rows, IDs and the original full-text index, never mutate the input.
            base = sqlite3.connect(private_base.resolve().as_uri() + "?mode=ro", uri=True)
            try:
                base.backup(conn)
            finally:
                base.close()
            original = {r[0]: SourceInfo(*r) for r in conn.execute(
                "SELECT code, name, homepage_url, license_code, distribution_scope, "
                "default_trust_rank, COALESCE(notes,'') FROM product_sources")}
            if sources.keys() & original.keys():
                conn.close()
                raise ValueError("A supplement must not redefine a public source")
            sources = {**original, **sources}
        conn.execute("PRAGMA journal_mode = OFF;")
        conn.execute("PRAGMA synchronous = OFF;")
        conn.execute("PRAGMA temp_store = MEMORY;")
        conn.executescript(self.schema_path.read_text(encoding="utf-8"))

        if private_listings is not None:
            # Generated by the retail builder. Partial records stay out of product_summary_v.
            conn.execute("ATTACH DATABASE ? AS inventory", (private_listings.resolve().as_uri() + "?mode=ro",))
            conn.executescript("""
                CREATE TABLE retail_listings AS SELECT * FROM inventory.listings;
                CREATE UNIQUE INDEX idx_retail_sku ON retail_listings(store,sku);
                CREATE INDEX idx_retail_status ON retail_listings(store,status);
                CREATE VIRTUAL TABLE retail_fts USING fts5(
                    name,brand,category,store,tokenize='unicode61 remove_diacritics 0');
                INSERT INTO retail_fts(rowid,name,brand,category,store)
                    SELECT rowid,name,brand,category,store FROM inventory.listings_fts;
                INSERT INTO retail_fts(retail_fts) VALUES('integrity-check');
                DETACH DATABASE inventory;
            """)
        source_ids = self._seed_reference_tables(conn, sources)
        brand_cache: dict[str, int] = {}
        mfg_cache: dict[str, int] = {}
        cat_cache: dict[str, int] = {}
        slug_to_pid: dict[str, int] = {}
        used_slugs = {row[0] for row in conn.execute("SELECT slug FROM products")}
        inserted = len(used_slugs)

        for prod in products:
            slug = prod.slug
            if slug in used_slugs:
                suffix = 2
                while f"{slug}-{suffix}" in used_slugs:
                    suffix += 1
                slug = f"{slug}-{suffix}"
            used_slugs.add(slug)

            src_id = source_ids[prod.primary_source_code]

            brand_id: int | None = None
            if prod.brand:
                b_norm = normalize_uk_search_text(prod.brand)
                if prod.brand not in brand_cache:
                    conn.execute(
                        "INSERT OR IGNORE INTO brands (canonical_name, normalized_name) VALUES (?, ?)",
                        (prod.brand, b_norm),
                    )
                    row = conn.execute(
                        "SELECT id FROM brands WHERE canonical_name = ?", (prod.brand,)
                    ).fetchone()
                    brand_cache[prod.brand] = int(row[0])
                brand_id = brand_cache[prod.brand]

            mfg_id: int | None = None
            if prod.manufacturer:
                m_norm = normalize_uk_search_text(prod.manufacturer)
                if prod.manufacturer not in mfg_cache:
                    conn.execute(
                        "INSERT OR IGNORE INTO manufacturers (name, normalized_name) VALUES (?, ?)",
                        (prod.manufacturer, m_norm),
                    )
                    row = conn.execute(
                        "SELECT id FROM manufacturers WHERE name = ?", (prod.manufacturer,)
                    ).fetchone()
                    mfg_cache[prod.manufacturer] = int(row[0])
                mfg_id = mfg_cache[prod.manufacturer]

            cur = conn.execute(
                """INSERT INTO products
                   (slug, product_kind, brand_id, manufacturer_id, country_of_origin, countries_sold_json,
                    net_weight_g, net_volume_ml, density_g_per_ml, default_basis, preparation_state,
                    fat_percent, trust_status, trust_rank, ua_relevance_score, verified_at, is_active)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1)""",
                (
                    slug,
                    prod.product_kind,
                    brand_id,
                    mfg_id,
                    prod.country_of_origin,
                    json.dumps(prod.countries_sold, ensure_ascii=False),
                    prod.net_weight_g,
                    prod.net_volume_ml,
                    prod.density_g_per_ml,
                    prod.default_basis,
                    prod.preparation_state,
                    prod.fat_percent,
                    prod.trust_status,
                    prod.trust_rank,
                    prod.ua_relevance_score,
                    prod.verified_at,
                ),
            )
            pid = int(cur.lastrowid)
            slug_to_pid[prod.slug] = pid

            # Initial version
            vcur = conn.execute(
                """INSERT INTO product_versions (product_id, version_number, effective_from, change_note, source_id)
                   VALUES (?, 1, ?, ?, ?)""",
                (pid, prod.verified_at or now_utc.strftime("%Y-%m-%d"), "Initial import", src_id),
            )
            vid = int(vcur.lastrowid)
            conn.execute("UPDATE products SET current_version_id = ? WHERE id = ?", (vid, pid))

            # Names
            if prod.name_uk:
                conn.execute(
                    """INSERT OR IGNORE INTO product_names (product_id, lang, name, normalized_name, is_primary)
                       VALUES (?, 'uk', ?, ?, 1)""",
                    (pid, prod.name_uk, normalize_uk_search_text(prod.name_uk)),
                )
            if prod.name_orig and prod.name_orig != prod.name_uk:
                conn.execute(
                    """INSERT OR IGNORE INTO product_names (product_id, lang, name, normalized_name, is_primary)
                       VALUES (?, ?, ?, ?, ?)""",
                    (
                        pid,
                        prod.lang_orig,
                        prod.name_orig,
                        normalize_uk_search_text(prod.name_orig),
                        0 if prod.name_uk else 1,
                    ),
                )

            # Aliases + Synonym dictionary expansions + Latin transliteration
            alias_texts: list[str] = []
            all_aliases = list(prod.aliases)
            for syn in self.synonyms.expand_text(prod.display_name()):
                all_aliases.append((syn, "synonym"))
            if prod.brand:
                for syn in self.synonyms.expand_text(prod.brand):
                    all_aliases.append((syn, "synonym"))
            lat_trans = transliterate_uk_to_lat(prod.display_name())
            if lat_trans and lat_trans != normalize_uk_search_text(prod.display_name()):
                all_aliases.append((lat_trans, "translit"))

            for alias_str, alias_type in all_aliases:
                norm_al = normalize_uk_search_text(alias_str)
                if not norm_al:
                    continue
                conn.execute(
                    """INSERT OR IGNORE INTO product_aliases (product_id, alias, normalized_alias, alias_type)
                       VALUES (?, ?, ?, ?)""",
                    (pid, alias_str, norm_al, alias_type),
                )
                alias_texts.append(norm_al)

            # Barcodes
            barcode_strs: list[str] = []
            for idx, bc in enumerate(prod.barcodes):
                bc_src_id = source_ids.get(bc.source_code, src_id)
                conn.execute(
                    """INSERT OR IGNORE INTO product_barcodes
                       (product_id, barcode, barcode_type, checksum_valid, is_primary, source_id)
                       VALUES (?, ?, ?, ?, ?, ?)""",
                    (
                        pid,
                        bc.barcode,
                        bc.barcode_type,
                        1 if bc.checksum_valid else 0,
                        1 if (bc.is_primary or idx == 0) else 0,
                        bc_src_id,
                    ),
                )
                barcode_strs.append(bc.barcode)

            # Categories
            cat_texts: list[str] = []
            for idx, (cslug, cname_uk, cname_en) in enumerate(prod.categories):
                cslug = cslug or slugify(cname_uk)
                if cslug not in cat_cache:
                    conn.execute(
                        "INSERT OR IGNORE INTO categories (slug, name_uk, name_en) VALUES (?, ?, ?)",
                        (cslug, cname_uk, cname_en),
                    )
                    row = conn.execute("SELECT id FROM categories WHERE slug = ?", (cslug,)).fetchone()
                    cat_cache[cslug] = int(row[0])
                conn.execute(
                    "INSERT OR IGNORE INTO product_categories (product_id, category_id, is_primary) VALUES (?, ?, ?)",
                    (pid, cat_cache[cslug], 1 if idx == 0 else 0),
                )
                cat_texts.append(normalize_uk_search_text(f"{cname_uk} {cname_en or ''}"))

            # Nutrients (NEVER equate NULL to 0)
            for (_code, _basis), nv in prod.nutrients.items():
                if nv.value is None:
                    continue
                n_src_id = source_ids.get(nv.source_code, src_id)
                conn.execute(
                    """INSERT OR REPLACE INTO product_nutrients
                       (product_id, version_id, nutrient_code, basis, value, unit, data_status, source_id, verified_at)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                    (
                        pid,
                        vid,
                        nv.nutrient_code,
                        nv.basis,
                        nv.value,
                        nv.unit,
                        nv.data_status,
                        n_src_id,
                        nv.verified_at,
                    ),
                )

            # Ingredients
            if prod.ingredients_text_uk:
                conn.execute(
                    """INSERT INTO product_ingredients (product_id, version_id, lang, ingredients_text)
                       VALUES (?, ?, 'uk', ?)""",
                    (pid, vid, prod.ingredients_text_uk),
                )
            if prod.ingredients_text_orig:
                conn.execute(
                    """INSERT INTO product_ingredients (product_id, version_id, lang, ingredients_text)
                       VALUES (?, ?, ?, ?)""",
                    (pid, vid, prod.lang_orig, prod.ingredients_text_orig),
                )

            # Allergens
            for al_code in prod.allergens_contains:
                conn.execute(
                    "INSERT OR IGNORE INTO allergens (code, name_uk, name_en) VALUES (?, ?, ?)",
                    (al_code, al_code, al_code),
                )
                conn.execute(
                    """INSERT OR IGNORE INTO product_allergens (product_id, allergen_code, presence_type, source_id)
                       VALUES (?, ?, 'contains', ?)""",
                    (pid, al_code, src_id),
                )
            for al_code in prod.allergens_may_contain:
                conn.execute(
                    "INSERT OR IGNORE INTO allergens (code, name_uk, name_en) VALUES (?, ?, ?)",
                    (al_code, al_code, al_code),
                )
                conn.execute(
                    """INSERT OR IGNORE INTO product_allergens (product_id, allergen_code, presence_type, source_id)
                       VALUES (?, ?, 'may_contain', ?)""",
                    (pid, al_code, src_id),
                )

            # Additives
            for ad_code in prod.additives:
                conn.execute(
                    """INSERT OR IGNORE INTO additives (code, name_uk, name_en, efsa_status)
                       VALUES (?, ?, ?, 'needs_reference_review')""",
                    (ad_code, ad_code, ad_code),
                )
                conn.execute(
                    """INSERT OR IGNORE INTO product_additives (product_id, additive_code, source_id)
                       VALUES (?, ?, ?)""",
                    (pid, ad_code, src_id),
                )

            # Portions
            for pt in prod.portions:
                pt_src_id = source_ids.get(pt.source_code, src_id)
                conn.execute(
                    """INSERT INTO product_portions
                       (product_id, label_uk, label_en, unit_type, quantity, gram_weight, ml_volume, is_default, source_id)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                    (
                        pid,
                        pt.label_uk,
                        pt.label_en,
                        pt.unit_type,
                        pt.quantity,
                        pt.gram_weight,
                        pt.ml_volume,
                        1 if pt.is_default else 0,
                        pt_src_id,
                    ),
                )

            # Source records
            for sr in prod.source_records:
                sr_src_id = source_ids.get(sr.source_code, src_id)
                conn.execute(
                    """INSERT OR IGNORE INTO source_records
                       (product_id, source_id, external_id, source_url, fetched_at, payload_hash, conflict_flags_json, raw_summary_json)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                    (
                        pid,
                        sr_src_id,
                        sr.external_id,
                        sr.source_url,
                        sr.fetched_at or now_utc.strftime("%Y-%m-%d"),
                        sr.payload_hash,
                        json.dumps(sr.conflict_flags, ensure_ascii=False),
                        json.dumps(sr.raw_summary, ensure_ascii=False),
                    ),
                )

            # Index in Ukrainian-aware FTS5 table (include apostrophe-free variant for robust matching)
            name_parts = [prod.name_uk or "", prod.name_orig or ""]
            name_norm = normalize_uk_search_text(" ".join(name_parts))
            if "'" in name_norm:
                name_norm = f"{name_norm} {name_norm.replace(chr(39), '')}"
            brand_norm = normalize_uk_search_text(prod.brand or "")
            if "'" in brand_norm:
                brand_norm = f"{brand_norm} {brand_norm.replace(chr(39), '')}"
            if prod.brand:
                brand_lat = transliterate_uk_to_lat(prod.brand)
                if brand_lat:
                    brand_norm = f"{brand_norm} {brand_lat}".strip()
            mfg_norm = normalize_uk_search_text(prod.manufacturer or "")
            cat_norm = " ".join(cat_texts)
            ing_norm = normalize_uk_search_text(prod.ingredients_text_uk or prod.ingredients_text_orig or "")
            bc_norm = " ".join(barcode_strs)

            conn.execute(
                """INSERT INTO products_fts
                   (product_id, name_norm, aliases_norm, brand_norm, manufacturer_norm, category_norm, ingredients_norm, barcodes_norm)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    pid,
                    name_norm,
                    " ".join(sorted(set(alias_texts))),
                    brand_norm,
                    mfg_norm,
                    cat_norm,
                    ing_norm[:1200],
                    bc_norm,
                ),
            )
            inserted += 1

        # Second pass: insert recipe tables linking ingredient_product_id and variant_product_id
        for prod in products:
            if not prod.recipe:
                continue
            pid = slug_to_pid[prod.slug]
            rec = prod.recipe
            rcur = conn.execute(
                """INSERT INTO recipes
                   (product_id, dish_category, default_servings, raw_total_weight_g,
                    cooked_yield_weight_g, yield_factor, cookware_tare_g, notes_uk)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    pid,
                    rec.dish_category,
                    rec.default_servings,
                    rec.raw_total_weight_g,
                    rec.cooked_yield_weight_g,
                    rec.yield_factor,
                    rec.cookware_tare_g,
                    rec.notes_uk,
                ),
            )
            rid = int(rcur.lastrowid)
            for idx, ing in enumerate(rec.ingredients):
                ing_pid = slug_to_pid.get(ing.ingredient_slug)
                net_g = round(ing.gross_weight_g * ing.edible_portion_factor, 2)
                conn.execute(
                    """INSERT INTO recipe_ingredients
                       (recipe_id, ingredient_product_id, ingredient_name_uk, gross_weight_g,
                        edible_portion_factor, net_weight_g, state, sort_order)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                    (rid, ing_pid, ing.ingredient_name_uk, ing.gross_weight_g, ing.edible_portion_factor, net_g, ing.state, idx),
                )
            for var in rec.variants:
                var_pid = slug_to_pid.get(var.get("variant_slug", ""))
                conn.execute(
                    """INSERT INTO recipe_variants (recipe_id, variant_name_uk, variant_product_id, description_uk)
                       VALUES (?, ?, ?, ?)""",
                    (rid, var["name_uk"], var_pid, var.get("description_uk")),
                )

        # Metadata
        metadata = {
            "schema_version": SCHEMA_VERSION,
            "etl_version": __version__,
            "catalog_version": version,
            "distribution_scope": profile,
            "built_at_utc": now_utc.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "min_app_version": "2.7.0",
            "product_count": str(inserted),
            "rejected_count": str(rejected_count),
            "merged_duplicates": str(merged_duplicates),
            "conflicts_count": str(conflicts),
            "sources": json.dumps(sorted(sources.keys())),
            "licenses": json.dumps(sorted({s.license_code for s in sources.values()})),
        }
        if private_base:
            metadata["base_sha256"] = _sha256_file(private_base)
            metadata["base_catalog_version"] = conn.execute(
                "SELECT value FROM catalog_metadata WHERE key='catalog_version'").fetchone()[0]
        conn.executemany(
            "INSERT OR REPLACE INTO catalog_metadata (key, value) VALUES (?, ?)",
            metadata.items(),
        )

        # Optimize FTS5 & SQLite
        conn.execute("INSERT INTO products_fts(products_fts) VALUES('optimize');")
        conn.execute("ANALYZE;")
        conn.commit()
        conn.execute("VACUUM;")
        conn.close()

        # Verify before atomic swap
        verify_sqlite_catalog(tmp_path, expected_profile=profile)
        tmp_path.replace(db_path)

        sha_sqlite = _sha256_file(db_path)
        sqlite_size = db_path.stat().st_size

        gz_path: Path | None = None
        sha_gz: str | None = None
        gz_size: int | None = None
        if compress:
            gz_path = output_dir / f"{db_name}.gz"
            with open(db_path, "rb") as src_f, gzip.open(gz_path, "wb", compresslevel=9) as dst_f:
                shutil.copyfileobj(src_f, dst_f)
            sha_gz = _sha256_file(gz_path)
            gz_size = gz_path.stat().st_size

        manifest_path = output_dir / "catalog_manifest.json"
        manifest: dict[str, Any] = {
            "schema_version": SCHEMA_VERSION,
            "catalog_version": version,
            "distribution_scope": profile,
            "created_at_utc": now_utc.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "min_compatible_app_version": "2.7.0",
            "record_count": inserted,
            "sources": [
                {
                    "code": s.code,
                    "name": s.name,
                    "license_code": s.license_code,
                    "distribution_scope": s.distribution_scope,
                }
                for s in sources.values()
            ],
            "licenses": [
                {
                    "code": LICENSES[lc].code,
                    "spdx_id": LICENSES[lc].spdx_id,
                    "redistribution_allowed": LICENSES[lc].redistribution_allowed,
                    "attribution": LICENSES[lc].attribution_text,
                }
                for lc in sorted({s.license_code for s in sources.values()})
            ],
            "sqlite_file": db_path.name,
            "sqlite_size_bytes": sqlite_size,
            "sqlite_sha256": sha_sqlite,
            "compressed_file": gz_path.name if gz_path else None,
            "compressed_size_bytes": gz_size,
            "compressed_sha256": sha_gz,
            "signature_algorithm": "Ed25519",
            "signature": None,
        }
        manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")

        return BuildStats(
            db_path=db_path,
            gz_path=gz_path,
            manifest_path=manifest_path,
            profile=profile,
            catalog_version=version,
            sha256_sqlite=sha_sqlite,
            sha256_gz=sha_gz,
            sqlite_size_bytes=sqlite_size,
            gz_size_bytes=gz_size,
            inserted_products=inserted,
            rejected_count=rejected_count,
            merged_duplicates=merged_duplicates,
            conflicts=conflicts,
            rejection_reasons=rejection_reasons or {},
        )


def verify_sqlite_catalog(db_path: Path, *, expected_profile: str | None = None) -> dict[str, Any]:
    """Run SQLite integrity_check, schema verification, FTS5 probe, and licensing scope check."""
    if not db_path.exists():
        raise FileNotFoundError(f"SQLite catalog not found: {db_path}")
    conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    try:
        integrity = conn.execute("PRAGMA integrity_check;").fetchone()[0]
        if integrity != "ok":
            raise RuntimeError(f"SQLite integrity_check failed: {integrity}")

        user_version = int(conn.execute("PRAGMA user_version;").fetchone()[0])
        if user_version < 1:
            raise RuntimeError(f"Invalid schema user_version: {user_version}")

        tables = {
            r[0]
            for r in conn.execute(
                "SELECT name FROM sqlite_master WHERE type IN ('table', 'view')"
            ).fetchall()
        }
        required = {
            "products", "product_versions", "product_barcodes", "product_names",
            "product_aliases", "brands", "manufacturers", "categories",
            "product_categories", "nutrients", "product_nutrients", "ingredients",
            "product_ingredients", "allergens", "product_allergens", "additives",
            "product_additives", "product_sources", "source_records",
            "source_licenses", "product_portions", "product_images", "recipes",
            "recipe_ingredients", "recipe_variants", "catalog_metadata",
            "products_fts", "product_summary_v",
        }
        missing = required - tables
        if missing:
            raise RuntimeError(f"Catalog missing required tables/views: {sorted(missing)}")

        meta = dict(conn.execute("SELECT key, value FROM catalog_metadata").fetchall())
        if expected_profile and meta.get("distribution_scope") != expected_profile:
            raise RuntimeError(
                f"Catalog profile mismatch: expected {expected_profile}, got {meta.get('distribution_scope')}"
            )
        if meta.get("distribution_scope") == "public":
            bad = conn.execute(
                """SELECT ps.code FROM product_sources ps
                   JOIN source_licenses sl ON sl.code = ps.license_code
                   WHERE ps.distribution_scope != 'public' OR sl.redistribution_allowed != 1"""
            ).fetchall()
            if bad:
                raise RuntimeError(f"Public catalog contains non-redistributable sources: {bad}")

        prod_count = int(conn.execute("SELECT COUNT(*) FROM products").fetchone()[0])
        fts_count = int(conn.execute("SELECT COUNT(*) FROM products_fts").fetchone()[0])
        return {
            "integrity_check": integrity,
            "user_version": user_version,
            "product_count": prod_count,
            "fts_count": fts_count,
            "distribution_scope": meta.get("distribution_scope"),
            "catalog_version": meta.get("catalog_version"),
        }
    finally:
        conn.close()
