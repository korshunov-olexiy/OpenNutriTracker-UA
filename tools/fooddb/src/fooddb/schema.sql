-- UAFoodDB SQLite 3 + FTS5 Canonical Schema
-- Schema Version: 1.0.0
PRAGMA foreign_keys = ON;
PRAGMA user_version = 1;

CREATE TABLE IF NOT EXISTS catalog_metadata (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS source_licenses (
    code TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    spdx_id TEXT,
    url TEXT,
    redistribution_allowed INTEGER NOT NULL CHECK (redistribution_allowed IN (0, 1)),
    attribution_text TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS product_sources (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    code TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    homepage_url TEXT,
    license_code TEXT NOT NULL REFERENCES source_licenses(code),
    distribution_scope TEXT NOT NULL CHECK (distribution_scope IN ('public', 'local_only')),
    default_trust_rank INTEGER NOT NULL,
    notes TEXT
);

CREATE TABLE IF NOT EXISTS brands (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    canonical_name TEXT NOT NULL UNIQUE,
    normalized_name TEXT NOT NULL,
    country_code TEXT
);
CREATE INDEX IF NOT EXISTS idx_brands_norm ON brands(normalized_name);

CREATE TABLE IF NOT EXISTS manufacturers (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE,
    normalized_name TEXT NOT NULL,
    country_code TEXT
);
CREATE INDEX IF NOT EXISTS idx_manufacturers_norm ON manufacturers(normalized_name);

CREATE TABLE IF NOT EXISTS categories (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    slug TEXT NOT NULL UNIQUE,
    parent_id INTEGER REFERENCES categories(id),
    name_uk TEXT NOT NULL,
    name_en TEXT
);

CREATE TABLE IF NOT EXISTS products (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    slug TEXT NOT NULL UNIQUE,
    product_kind TEXT NOT NULL CHECK (product_kind IN ('packaged', 'basic', 'recipe')),
    brand_id INTEGER REFERENCES brands(id),
    manufacturer_id INTEGER REFERENCES manufacturers(id),
    country_of_origin TEXT,
    countries_sold_json TEXT NOT NULL DEFAULT '[]',
    net_weight_g REAL,
    net_volume_ml REAL,
    density_g_per_ml REAL,
    default_basis TEXT NOT NULL DEFAULT 'per_100g' CHECK (default_basis IN ('per_100g', 'per_100ml', 'per_serving')),
    preparation_state TEXT NOT NULL DEFAULT 'unknown' CHECK (
        preparation_state IN ('raw', 'boiled', 'fried', 'baked', 'steamed', 'dried', 'smoked', 'fermented', 'canned', 'frozen', 'ready', 'unknown')
    ),
    fat_percent REAL,
    trust_status TEXT NOT NULL DEFAULT 'unverified' CHECK (
        trust_status IN (
            'verified_label',
            'manufacturer',
            'reference',
            'calculated',
            'estimated',
            'needs_review',
            'conflicting',
            'no_info',
            'unverified'
        )
    ),
    trust_rank INTEGER NOT NULL DEFAULT 6,
    ua_relevance_score REAL NOT NULL DEFAULT 0.0,
    verified_at TEXT,
    is_active INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0, 1)),
    current_version_id INTEGER
);
CREATE INDEX IF NOT EXISTS idx_products_kind ON products(product_kind);
CREATE INDEX IF NOT EXISTS idx_products_brand ON products(brand_id);
CREATE INDEX IF NOT EXISTS idx_products_trust ON products(trust_rank, ua_relevance_score DESC);

CREATE TABLE IF NOT EXISTS product_versions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    product_id INTEGER NOT NULL REFERENCES products(id) ON DELETE CASCADE,
    version_number INTEGER NOT NULL DEFAULT 1,
    effective_from TEXT NOT NULL,
    change_note TEXT,
    source_id INTEGER NOT NULL REFERENCES product_sources(id),
    UNIQUE(product_id, version_number)
);
CREATE INDEX IF NOT EXISTS idx_product_versions_prod ON product_versions(product_id);

CREATE TABLE IF NOT EXISTS product_barcodes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    product_id INTEGER NOT NULL REFERENCES products(id) ON DELETE CASCADE,
    barcode TEXT NOT NULL,
    barcode_type TEXT NOT NULL CHECK (barcode_type IN ('EAN-13', 'EAN-8', 'UPC-A', 'UPC-E', 'GTIN-14', 'INTERNAL')),
    checksum_valid INTEGER NOT NULL CHECK (checksum_valid IN (0, 1)),
    is_primary INTEGER NOT NULL DEFAULT 0 CHECK (is_primary IN (0, 1)),
    source_id INTEGER NOT NULL REFERENCES product_sources(id),
    UNIQUE(product_id, barcode)
);
CREATE INDEX IF NOT EXISTS idx_product_barcodes_code ON product_barcodes(barcode);
CREATE INDEX IF NOT EXISTS idx_product_barcodes_prod ON product_barcodes(product_id);

CREATE TABLE IF NOT EXISTS product_names (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    product_id INTEGER NOT NULL REFERENCES products(id) ON DELETE CASCADE,
    lang TEXT NOT NULL,
    name TEXT NOT NULL,
    normalized_name TEXT NOT NULL,
    is_primary INTEGER NOT NULL DEFAULT 0 CHECK (is_primary IN (0, 1)),
    UNIQUE(product_id, lang, name)
);
CREATE INDEX IF NOT EXISTS idx_product_names_prod ON product_names(product_id, lang);
CREATE INDEX IF NOT EXISTS idx_product_names_norm ON product_names(normalized_name);

CREATE TABLE IF NOT EXISTS product_aliases (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    product_id INTEGER NOT NULL REFERENCES products(id) ON DELETE CASCADE,
    alias TEXT NOT NULL,
    normalized_alias TEXT NOT NULL,
    alias_type TEXT NOT NULL DEFAULT 'synonym' CHECK (alias_type IN ('synonym', 'colloquial', 'translit', 'abbreviation', 'legacy')),
    UNIQUE(product_id, normalized_alias)
);
CREATE INDEX IF NOT EXISTS idx_product_aliases_prod ON product_aliases(product_id);

CREATE TABLE IF NOT EXISTS product_categories (
    product_id INTEGER NOT NULL REFERENCES products(id) ON DELETE CASCADE,
    category_id INTEGER NOT NULL REFERENCES categories(id) ON DELETE CASCADE,
    is_primary INTEGER NOT NULL DEFAULT 0 CHECK (is_primary IN (0, 1)),
    PRIMARY KEY (product_id, category_id)
);

CREATE TABLE IF NOT EXISTS nutrients (
    code TEXT PRIMARY KEY,
    name_uk TEXT NOT NULL,
    name_en TEXT NOT NULL,
    default_unit TEXT NOT NULL CHECK (default_unit IN ('kcal', 'kJ', 'g', 'mg', 'ug')),
    nutrient_group TEXT NOT NULL CHECK (nutrient_group IN ('energy', 'macro', 'lipid', 'mineral', 'vitamin', 'other'))
);

CREATE TABLE IF NOT EXISTS product_nutrients (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    product_id INTEGER NOT NULL REFERENCES products(id) ON DELETE CASCADE,
    version_id INTEGER REFERENCES product_versions(id) ON DELETE CASCADE,
    nutrient_code TEXT NOT NULL REFERENCES nutrients(code),
    basis TEXT NOT NULL DEFAULT 'per_100g' CHECK (basis IN ('per_100g', 'per_100ml', 'per_serving')),
    value REAL,
    unit TEXT NOT NULL CHECK (unit IN ('kcal', 'kJ', 'g', 'mg', 'ug')),
    data_status TEXT NOT NULL DEFAULT 'unverified' CHECK (
        data_status IN (
            'verified_label',
            'manufacturer',
            'reference',
            'calculated',
            'estimated',
            'needs_review',
            'conflicting',
            'no_info',
            'unverified'
        )
    ),
    source_id INTEGER NOT NULL REFERENCES product_sources(id),
    verified_at TEXT,
    UNIQUE(product_id, version_id, nutrient_code, basis)
);
CREATE INDEX IF NOT EXISTS idx_product_nutrients_prod ON product_nutrients(product_id, basis);
CREATE INDEX IF NOT EXISTS idx_product_nutrients_code ON product_nutrients(nutrient_code);

CREATE TABLE IF NOT EXISTS ingredients (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name_uk TEXT NOT NULL UNIQUE,
    name_orig TEXT
);

CREATE TABLE IF NOT EXISTS product_ingredients (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    product_id INTEGER NOT NULL REFERENCES products(id) ON DELETE CASCADE,
    version_id INTEGER REFERENCES product_versions(id) ON DELETE CASCADE,
    lang TEXT NOT NULL DEFAULT 'uk',
    ingredients_text TEXT NOT NULL,
    ingredient_id INTEGER REFERENCES ingredients(id),
    position INTEGER,
    percent_estimate REAL
);
CREATE INDEX IF NOT EXISTS idx_product_ingredients_prod ON product_ingredients(product_id);

CREATE TABLE IF NOT EXISTS allergens (
    code TEXT PRIMARY KEY,
    name_uk TEXT NOT NULL,
    name_en TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS product_allergens (
    product_id INTEGER NOT NULL REFERENCES products(id) ON DELETE CASCADE,
    allergen_code TEXT NOT NULL REFERENCES allergens(code),
    presence_type TEXT NOT NULL CHECK (presence_type IN ('contains', 'may_contain', 'unknown')),
    source_id INTEGER NOT NULL REFERENCES product_sources(id),
    PRIMARY KEY (product_id, allergen_code, presence_type)
);

CREATE TABLE IF NOT EXISTS additives (
    code TEXT PRIMARY KEY,
    name_uk TEXT NOT NULL,
    name_en TEXT NOT NULL,
    functional_class TEXT,
    efsa_status TEXT NOT NULL,
    who_adi TEXT,
    notes_uk TEXT,
    reference_url TEXT
);

CREATE TABLE IF NOT EXISTS product_additives (
    product_id INTEGER NOT NULL REFERENCES products(id) ON DELETE CASCADE,
    additive_code TEXT NOT NULL REFERENCES additives(code),
    source_id INTEGER NOT NULL REFERENCES product_sources(id),
    PRIMARY KEY (product_id, additive_code)
);

CREATE TABLE IF NOT EXISTS source_records (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    product_id INTEGER NOT NULL REFERENCES products(id) ON DELETE CASCADE,
    source_id INTEGER NOT NULL REFERENCES product_sources(id),
    external_id TEXT NOT NULL,
    source_url TEXT,
    fetched_at TEXT NOT NULL,
    payload_hash TEXT,
    conflict_flags_json TEXT NOT NULL DEFAULT '[]',
    raw_summary_json TEXT NOT NULL DEFAULT '{}',
    UNIQUE(source_id, external_id, product_id)
);
CREATE INDEX IF NOT EXISTS idx_source_records_prod ON source_records(product_id);
CREATE INDEX IF NOT EXISTS idx_source_records_ext ON source_records(source_id, external_id);

CREATE TABLE IF NOT EXISTS product_portions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    product_id INTEGER NOT NULL REFERENCES products(id) ON DELETE CASCADE,
    label_uk TEXT NOT NULL,
    label_en TEXT,
    unit_type TEXT NOT NULL CHECK (unit_type IN ('g', 'ml', 'piece', 'tbsp', 'tsp', 'cup', 'slice', 'bowl', 'serving')),
    quantity REAL NOT NULL DEFAULT 1.0,
    gram_weight REAL,
    ml_volume REAL,
    is_default INTEGER NOT NULL DEFAULT 0 CHECK (is_default IN (0, 1)),
    source_id INTEGER NOT NULL REFERENCES product_sources(id)
);
CREATE INDEX IF NOT EXISTS idx_product_portions_prod ON product_portions(product_id);

CREATE TABLE IF NOT EXISTS product_images (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    product_id INTEGER NOT NULL REFERENCES products(id) ON DELETE CASCADE,
    image_type TEXT NOT NULL CHECK (image_type IN ('front', 'nutrition', 'ingredients', 'thumb')),
    remote_url TEXT NOT NULL,
    license_code TEXT REFERENCES source_licenses(code),
    attribution TEXT
);

CREATE TABLE IF NOT EXISTS recipes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    product_id INTEGER NOT NULL UNIQUE REFERENCES products(id) ON DELETE CASCADE,
    dish_category TEXT NOT NULL,
    default_servings REAL NOT NULL DEFAULT 4.0,
    raw_total_weight_g REAL NOT NULL,
    cooked_yield_weight_g REAL NOT NULL,
    yield_factor REAL NOT NULL,
    cookware_tare_g REAL,
    notes_uk TEXT
);

CREATE TABLE IF NOT EXISTS recipe_ingredients (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    recipe_id INTEGER NOT NULL REFERENCES recipes(id) ON DELETE CASCADE,
    ingredient_product_id INTEGER REFERENCES products(id),
    ingredient_name_uk TEXT NOT NULL,
    gross_weight_g REAL NOT NULL,
    edible_portion_factor REAL NOT NULL DEFAULT 1.0,
    net_weight_g REAL NOT NULL,
    state TEXT NOT NULL DEFAULT 'raw',
    sort_order INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_recipe_ingredients_recipe ON recipe_ingredients(recipe_id);

CREATE TABLE IF NOT EXISTS recipe_variants (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    recipe_id INTEGER NOT NULL REFERENCES recipes(id) ON DELETE CASCADE,
    variant_name_uk TEXT NOT NULL,
    variant_product_id INTEGER REFERENCES products(id),
    description_uk TEXT
);

CREATE TABLE IF NOT EXISTS weighted_barcode_rules (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    store_code TEXT NOT NULL,
    store_name_uk TEXT NOT NULL,
    prefix TEXT NOT NULL,
    barcode_length INTEGER NOT NULL DEFAULT 13,
    plu_start INTEGER NOT NULL,
    plu_length INTEGER NOT NULL,
    value_type TEXT NOT NULL CHECK (value_type IN ('weight_g', 'weight_kg_3dec', 'price_kopiyka')),
    value_start INTEGER NOT NULL,
    value_length INTEGER NOT NULL,
    value_divisor REAL NOT NULL DEFAULT 1.0,
    enabled INTEGER NOT NULL DEFAULT 1 CHECK (enabled IN (0, 1)),
    notes_uk TEXT,
    UNIQUE(store_code, prefix)
);

-- Ukrainian-aware FTS5 search index (NO English Porter stemming; diacritics preserved for ї/є/ґ/і)
CREATE VIRTUAL TABLE IF NOT EXISTS products_fts USING fts5(
    product_id UNINDEXED,
    name_norm,
    aliases_norm,
    brand_norm,
    manufacturer_norm,
    category_norm,
    ingredients_norm,
    barcodes_norm,
    tokenize = 'unicode61 remove_diacritics 0'
);

-- Fast denormalized summary view for Flutter pagination without loading entire catalog into RAM
CREATE VIEW IF NOT EXISTS product_summary_v AS
SELECT
    p.id,
    p.slug,
    p.product_kind,
    COALESCE(
        (SELECT pn.name FROM product_names pn WHERE pn.product_id = p.id AND pn.lang = 'uk' AND pn.is_primary = 1 LIMIT 1),
        (SELECT pn.name FROM product_names pn WHERE pn.product_id = p.id AND pn.lang = 'uk' LIMIT 1),
        (SELECT pn.name FROM product_names pn WHERE pn.product_id = p.id AND pn.is_primary = 1 LIMIT 1),
        (SELECT pn.name FROM product_names pn WHERE pn.product_id = p.id LIMIT 1)
    ) AS display_name_uk,
    (SELECT pn.name FROM product_names pn WHERE pn.product_id = p.id AND pn.lang != 'uk' LIMIT 1) AS original_name,
    b.canonical_name AS brand_name,
    m.name AS manufacturer_name,
    (SELECT pb.barcode FROM product_barcodes pb WHERE pb.product_id = p.id AND pb.checksum_valid = 1 ORDER BY pb.is_primary DESC, pb.id ASC LIMIT 1) AS primary_barcode,
    p.country_of_origin,
    p.net_weight_g,
    p.net_volume_ml,
    p.density_g_per_ml,
    p.default_basis,
    p.preparation_state,
    p.fat_percent,
    p.trust_status,
    p.trust_rank,
    p.ua_relevance_score,
    p.verified_at,
    (SELECT n.value FROM product_nutrients n WHERE n.product_id = p.id AND n.nutrient_code = 'energy_kcal' AND n.basis = p.default_basis LIMIT 1) AS energy_kcal,
    (SELECT n.value FROM product_nutrients n WHERE n.product_id = p.id AND n.nutrient_code = 'energy_kj' AND n.basis = p.default_basis LIMIT 1) AS energy_kj,
    (SELECT n.value FROM product_nutrients n WHERE n.product_id = p.id AND n.nutrient_code = 'proteins' AND n.basis = p.default_basis LIMIT 1) AS proteins_g,
    (SELECT n.value FROM product_nutrients n WHERE n.product_id = p.id AND n.nutrient_code = 'fat' AND n.basis = p.default_basis LIMIT 1) AS fat_g,
    (SELECT n.value FROM product_nutrients n WHERE n.product_id = p.id AND n.nutrient_code = 'saturated_fat' AND n.basis = p.default_basis LIMIT 1) AS saturated_fat_g,
    (SELECT n.value FROM product_nutrients n WHERE n.product_id = p.id AND n.nutrient_code = 'carbohydrates' AND n.basis = p.default_basis LIMIT 1) AS carbohydrates_g,
    (SELECT n.value FROM product_nutrients n WHERE n.product_id = p.id AND n.nutrient_code = 'sugars' AND n.basis = p.default_basis LIMIT 1) AS sugars_g,
    (SELECT n.value FROM product_nutrients n WHERE n.product_id = p.id AND n.nutrient_code = 'fiber' AND n.basis = p.default_basis LIMIT 1) AS fiber_g,
    (SELECT n.value FROM product_nutrients n WHERE n.product_id = p.id AND n.nutrient_code = 'salt' AND n.basis = p.default_basis LIMIT 1) AS salt_g,
    (SELECT n.value FROM product_nutrients n WHERE n.product_id = p.id AND n.nutrient_code = 'sodium' AND n.basis = p.default_basis LIMIT 1) AS sodium_mg,
    (SELECT pi.ingredients_text FROM product_ingredients pi WHERE pi.product_id = p.id ORDER BY CASE WHEN pi.lang = 'uk' THEN 0 ELSE 1 END, pi.id ASC LIMIT 1) AS ingredients_text
FROM products p
LEFT JOIN brands b ON b.id = p.brand_id
LEFT JOIN manufacturers m ON m.id = p.manufacturer_id
WHERE p.is_active = 1;
