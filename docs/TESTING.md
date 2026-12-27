# OpenNutriTracker UA — Testing Strategy & Acceptance Benchmarks

## 1. Python ETL Test Suite (`tools/fooddb/tests/`)

Run with `pytest` (Python 3.11–3.13, Termux & GitHub Actions):
- **Normalization**: HTML entities, NFC Unicode, Ukrainian apostrophes (`'`, `’`, `` ` ``, `ʼ`), decimal commas/dots, unit conversions (`g`/`mg`/`µg`/`kcal`/`kJ`/`ml`/`l`), promotional noise stripping, brand normalization.
- **Barcodes & GTIN**: EAN-8, EAN-13, UPC-A, UPC-E, GTIN-14 check-digit validation, rejection of internal store SKUs as GTIN, configurable store weighted barcode decoding.
- **Parsers**: Open Food Facts (Parquet/JSONL), USDA FoodData Central (SR Legacy & Foundation), Silpo (`xProduct` + JSON-LD), ATB (nutrition extraction from Ukrainian text descriptions), generic JSON-LD store adapters.
- **Validation & Conflicts**: `NULL ≠ 0`, physical plausibility (sugars ≤ carbs, sat fat ≤ fat, macros ≤ 100g), Atwater/EU 1169/2011 energy checks with fiber/alcohol/polyols, per-nutrient source priority & conflict preservation.
- **Deduplication**: Exact GTIN merge; strict refusal to auto-merge differing fat %, flavors, or preparation states via fuzzy matching.
- **SQLite + FTS5**: Schema DDL, `PRAGMA integrity_check`, FTS5 Ukrainian control queries (`молоко яготин`, `яготинське 2.6`, `яготинське 2,6%`, `творог`, `сир кисломолочний`, `гречка`, `гречана каша`, `куряче філе`, `буряк варений`, `олія олейна`, `м'ясо`, `м’ясо`, `борщ`, `вареники`), idempotent/repeatable builds.
- **Licensing Gate**: Refusal to include `local_only` / non-redistributable sources in `--profile public` builds; fixtures never leaked into production DB.
- **Security**: SQL injection payloads, unsafe URLs, malformed JSON, corrupt SQLite detection, path traversal, archive bombs, oversized files.

## 2. Flutter Test Suite (`test/`)

Run via GitHub Actions (`flutter analyze` + `flutter test`):
- Upstream regression suite (all existing OpenNutriTracker unit & widget tests must continue passing).
- UAFoodDB SQLite + FTS5 service & repository tests (search, barcode, pagination, offline mode, asset initialization).
- Deterministic `NutritionCalculator` reference tests (100% pass required).
- Signed catalog update & rollback tests (valid signature accepted, tampered file/bad signature rejected, personal Hive untouched).
- Full backup/restore & Ukrainian localization tests.

## 3. Target Acceptance Metrics (Measured & Reported Factually)

| Metric | Target |
|---|---|
| Local barcode lookup latency | p95 ≤ 100 ms |
| Local Ukrainian text search latency | p95 ≤ 200 ms |
| Control basket Top-5 accuracy | ≥ 95% |
| Reference calculation accuracy | 100% of test cases |
| Historical diary preservation on catalog update | 100% (zero mutation) |
| Offline-only network calls | 0 |
| `flutter analyze` critical errors | 0 |
