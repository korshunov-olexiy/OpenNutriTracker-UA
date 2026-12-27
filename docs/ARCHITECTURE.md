# OpenNutriTracker UA — Architecture

## 1. Upstream Foundation

OpenNutriTracker UA is a Ukrainian, offline-first adaptation of [OpenNutriTracker](https://github.com/simonoppowa/OpenNutriTracker) (`v2.7.0`, commit `5048a9b57f4ab08b17699af556c280f7f058e07c`, GPL-3.0).

We preserve the upstream Flutter Clean Architecture (`lib/core/`, `lib/features/`, `flutter_bloc`, `get_it`), all existing features, all existing UI languages, and the AES-256 encrypted `hive_ce` personal data store.

## 2. Storage Separation (Strict Boundary)

Personal user data and the reference food catalog **never** share a database file:

| Store | Engine | Encryption | Lifecycle | Contains |
|---|---|---|---|---|
| **Personal Store** | `hive_ce` (14 boxes) | AES-256 (`flutter_secure_storage`) | Preserved across app & catalog updates; included in personal backups | Profile, food diary (`IntakeBox`), tracked days, custom meals, user recipes, favourites, weight log, water, fasting, config, cached external lookups |
| **UAFoodDB Catalog** | SQLite 3 + FTS5 (`uafooddb.sqlite`) | Public read-only catalog (verified by Ed25519 signature + SHA-256 on update) | Bundled initial catalog in APK assets; atomically replaceable independently of APK and personal diary | Packaged products, basic foods (USDA/BLS), curated Ukrainian recipes, barcodes, nutrients, ingredients, allergens, additives, portions, synonyms, provenance, licenses |
| **External Cache** | `hive_ce` (`CachedOffMealBox`) | AES-256 | Optional opt-in network lookup cache (90-day TTL) | Optional online Open Food Facts lookups when network access is allowed |

## 3. Target Device & Platform

- **Primary target**: Google Pixel Fold (2023), Android 17, `arm64-v8a`, dual screens (outer cover display + unfolded inner tablet display).
- **Wearable integration**: Garmin Venu 3 via Garmin Connect → official Android Health Connect API (read-only, minimum required permissions, zero double counting).
- **Coexistence**: Unique `applicationId` (`ua.opennutritracker.app`) allows installation side-by-side with upstream OpenNutriTracker without breaking providers or Health Connect.

## 4. UAFoodDB Subsystem (`tools/fooddb/` + `lib/core/data/fooddb/`)

### 4.1 Python ETL (`tools/fooddb/`)
- **Adapters** (`sources/`): Pluggable `BaseSourceAdapter` interface (`discover → fetch → parse → normalize → validate → export`).
  - Public distributable sources: Open Food Facts (bulk Parquet/JSONL, ODbL-1.0), USDA FoodData Central (Foundation + SR Legacy, CC0-1.0), German BLS 4.0 (CC BY 4.0), curated Ukrainian dishes calculated strictly from reference ingredients.
  - Local-only opt-in supermarket adapters (`silpo`, `atb`, `varus`, `novus`, `fora`, `auchan`, `metro`): strictly isolated from public APK / GitHub Releases unless redistribution rights are explicitly confirmed.
- **Normalization** (`normalization/`): HTML entity decoding, NFC Unicode normalization, Ukrainian apostrophe unification (`'` / `’` / `` ` `` / `ʼ`), decimal comma/dot normalization, unit conversion, GTIN check-digit validation (EAN-8/EAN-13/UPC-A/UPC-E/GTIN-14), brand/category normalization, Ukrainian synonym dictionary.
- **Validation** (`validation/`): Physical plausibility checks, NULL ≠ 0 enforcement, provenance & trust tier ranking, energy reconciliation (EU Regulation 1169/2011 / Atwater with fiber/alcohol/polyols where known), conflict preservation.
- **Deduplication** (`deduplication/`): Automatic merge only on verified GTIN or strict composite rules (never merging differing fat %, flavor, preparation state, or recipe via fuzzy match).
- **SQLite Exporter** (`exporters/`): Builds normalized SQLite + FTS5 index, runs `PRAGMA integrity_check`, `ANALYZE`, `VACUUM`, emits JSON + Markdown quality reports, manifest, SHA-256, and optional Ed25519 signature.

### 4.2 Flutter Integration (`lib/core/data/fooddb/` & `lib/features/`)
- **SQLite Driver**: `sqflite` / `sqlite3` (FTS5-enabled on Android ARM64 via `sqlite3_flutter_libs` or `sqflite_common_ffi` for Dart/Flutter unit tests) running queries asynchronously without blocking the UI thread, with pagination and zero full-catalog RAM loading.
- **Lookup Precedence (Barcode & Search)**:
  1. User's own custom confirmed products (`CustomMealBox`) & user recipes (`RecipeBox`)
  2. Local `UAFoodDB` SQLite + FTS5 catalog (instant, 100% offline)
  3. Local cached external records (`CachedOffMealBox`)
  4. Optional external Open Food Facts (only if offline-only mode is disabled)
  5. Manual creation or offline OCR label capture
- **Deterministic Nutrition Calculator** (`lib/core/utils/calc/nutrition_calculator.dart`): Pure Dart deterministic calculations for portions (g, ml via known density, pieces, product-specific spoons/cups), kcal↔kJ, salt↔sodium, total vs added sugars, unit conversions (g/mg/µg), and recipe yield / cookware tare weight.

## 5. Offline-First & Privacy Guarantee

- Zero mandatory accounts, zero ads, zero paid APIs, zero hidden analytics/telemetry (Sentry disabled by default).
- Full offline-only mode blocks all optional remote requests (OFF, Supabase, update checks) while keeping UAFoodDB search, barcode scanning, diary, recipes, analytics, and backups 100% functional.
