# UAFoodDB — SQLite & FTS5 Database Schema

Schema Version: **`1.0.0`** (`PRAGMA user_version = 1`).
Engine: SQLite 3 (tested on SQLite 3.53.2 with FTS5 enabled).

## 1. Design Rules

1. **NULL ≠ 0**: Missing nutrient values are **never** stored as `0.0`. Unknown values are omitted from `product_nutrients` or stored as `NULL` with status `no_info`.
2. **Explicit Units & Measurement Basis**: Every nutrient record specifies `basis` (`per_100g`, `per_100ml`, `per_serving`), `unit` (`kcal`, `kJ`, `g`, `mg`, `ug`), `data_status`, `source_id`, and `verified_at`.
3. **Versioned Products**: `products` + `product_versions` allow tracking formula changes over time without mutating historical user diary entries (personal diary lives in encrypted Hive and snapshots logged values).
4. **GTIN Hygiene**: Only checksum-valid EAN-8, EAN-13, UPC-A, UPC-E, and GTIN-14 codes are stored in `product_barcodes`. Store SKUs (e.g., Silpo `externalProductId`) are stored only in `source_records.external_id`.
5. **Weighted Store Barcodes**: Prefix rules (e.g., `20`–`29` in-store EAN-13 weight/price codes) are stored as configurable rules per retail chain — never guessed universally.
6. **Ukrainian-Aware FTS5 Search**: Dedicated `products_fts` virtual table (`tokenize='unicode61 remove_diacritics 0'`) stores pre-normalized Ukrainian text (unified apostrophe `'`, normalized decimal separators `2.6` / `2,6`, lowercased, Ukrainian synonym expansions, brand, manufacturer, category, ingredients, barcodes) without English Porter stemming.

## 2. Tables (26 Core Entities + FTS5 + Weighted Rules)

1. `catalog_metadata` — schema version, catalog version, profile (`public` / `local_only`), build timestamp, record counts, SHA-256, min app version.
2. `source_licenses` — SPDX ID, name, URL, `redistribution_allowed` (0/1), attribution text.
3. `product_sources` — source registry (`off`, `usda_sr_legacy`, `usda_foundation`, `bls_4_0`, `ua_recipes`, `silpo`, `atb`, etc.) linked to `source_licenses`.
4. `brands` — normalized canonical brand names and Ukrainian/Latin variants.
5. `manufacturers` — manufacturer name, country code.
6. `categories` — hierarchical food categories (`parent_id`, Ukrainian & English names, slug).
7. `products` — core product record (`id`, `slug`, `product_kind`: `packaged`/`basic`/`recipe`, `brand_id`, `manufacturer_id`, `country_of_origin`, `countries_sold_json`, `net_weight_g`, `net_volume_ml`, `density_g_per_ml`, `default_basis`, `preparation_state`: `raw`/`boiled`/`fried`/`baked`/`dried`/`ready`/`unknown`, `trust_status`, `trust_rank`, `verified_at`, `is_active`, `current_version_id`).
8. `product_versions` — versioned snapshots (`id`, `product_id`, `version_number`, `effective_from`, `change_note`, `source_id`).
9. `product_barcodes` — (`id`, `product_id`, `barcode`, `barcode_type`: `EAN-13`/`EAN-8`/`UPC-A`/`UPC-E`/`GTIN-14`/`INTERNAL`, `checksum_valid`, `is_primary`, `source_id`). Indexed on `barcode` for sub-10ms lookup.
10. `product_names` — multilingual names (`product_id`, `lang`, `name`, `normalized_name`, `is_primary`).
11. `product_aliases` — synonyms, colloquial names, Ukrainian/surzhyk/transliteration forms (`product_id`, `alias`, `normalized_alias`, `alias_type`).
12. `product_categories` — M:N link (`product_id`, `category_id`, `is_primary`).
13. `nutrients` — canonical nutrient registry (`code`, `name_uk`, `name_en`, `default_unit`, `nutrient_group`: `energy`/`macro`/`lipid`/`mineral`/`vitamin`/`other`). Includes `energy_kcal`, `energy_kj`, `proteins`, `fat`, `saturated_fat`, `monounsaturated_fat`, `polyunsaturated_fat`, `trans_fat`, `carbohydrates`, `sugars`, `added_sugars`, `fiber`, `starch`, `salt`, `sodium`, `cholesterol`, `water`, plus vitamins (A, B1, B2, B3/niacin, B6, B9/folate, B12, C, D, E, K) and minerals (Ca, Fe, Mg, P, K, Zn, Se, I).
14. `product_nutrients` — (`product_id`, `version_id`, `nutrient_code`, `basis`, `value`, `unit`, `data_status`, `source_id`, `verified_at`).
15. `ingredients` — normalized ingredient vocabulary (`id`, `name_uk`, `name_orig`).
16. `product_ingredients` — full raw composition text + structured ingredient links (`product_id`, `version_id`, `lang`, `ingredients_text`, `position`, `ingredient_id`, `percent_estimate`).
17. `allergens` — EU 14 + UA allergen taxonomy (`code`, `name_uk`, `name_en`).
18. `product_allergens` — (`product_id`, `allergen_code`, `presence_type`: `contains`/`may_contain`/`unknown`, `source_id`). Absence of rows means `unknown`, never "allergen-free".
19. `additives` — E-number registry (`code`, `name_uk`, `name_en`, `functional_class`, `efsa_status`, `who_adi`, `notes_uk`, `reference_url`). Neutral, evidence-based EFSA/WHO facts.
20. `product_additives` — (`product_id`, `additive_code`, `source_id`).
21. `source_records` — raw source provenance & conflict tracking (`id`, `product_id`, `source_id`, `external_id`, `source_url`, `fetched_at`, `payload_hash`, `conflict_flags_json`, `raw_summary_json`).
22. `product_portions` — (`id`, `product_id`, `label_uk`, `label_en`, `unit_type`: `g`/`ml`/`piece`/`tbsp`/`tsp`/`cup`/`slice`/`serving`, `quantity`, `gram_weight`, `ml_volume`, `is_default`, `source_id`).
23. `product_images` — (`id`, `product_id`, `image_type`, `remote_url`, `license_code`, `attribution`).
24. `recipes` — Ukrainian & reference dishes (`id`, `product_id`, `dish_category`, `default_servings`, `raw_total_weight_g`, `cooked_yield_weight_g`, `yield_factor`, `cookware_tare_g`, `notes_uk`).
25. `recipe_ingredients` — (`id`, `recipe_id`, `ingredient_product_id`, `ingredient_name_uk`, `gross_weight_g`, `edible_portion_factor`, `net_weight_g`, `state`, `sort_order`).
26. `recipe_variants` — (`id`, `recipe_id`, `variant_name_uk`, `variant_product_id`, `description_uk`).
27. `weighted_barcode_rules` — configurable per-store weighted barcode decoding rules (`store_code`, `prefix`, `plu_start`, `plu_len`, `weight_start`, `weight_len`, `weight_divisor`, `enabled`).
28. `products_fts` — FTS5 virtual table (`product_id UNINDEXED`, `name_norm`, `aliases_norm`, `brand_norm`, `category_norm`, `ingredients_norm`, `barcodes_norm`).

## 3. Canonical SQL DDL

The executable DDL lives in [`tools/fooddb/src/fooddb/schema.sql`](../tools/fooddb/src/fooddb/schema.sql) and is verified automatically by `tools/fooddb/tests/test_schema.py` and CI.
