# OpenNutriTracker UA — Roadmap

## Release Milestones

### Milestone 0 — Baseline & Governance (Stage 0)
- Audit upstream `v2.7.0` (`5048a9b5`), configure `origin` / `upstream`, verify baseline GitHub Actions Flutter CI + ARM64 debug APK build.
- Establish full documentation suite (`docs/`) and Termux build/status automation (`scripts/`).

### Milestone 1 — UAFoodDB Core & ETL Pipeline (Stage 1)
- Normalized 26-table SQLite 3 + FTS5 schema (`tools/fooddb`).
- Reproducible Python ETL CLI (`doctor`, `sources`, `fetch`, `import`, `normalize`, `validate`, `deduplicate`, `build`, `report`, `benchmark`, `verify`, `export`).
- Real open-license data ingestion: USDA FoodData Central (SR Legacy + Foundation, CC0), Open Food Facts Ukraine market (Parquet bulk export, ODbL-1.0), optional BLS 4.0 (CC BY 4.0), and 30+ traditional Ukrainian dishes calculated from reference ingredients.
- Independent `local_only` adapters for Ukrainian supermarkets (`silpo`, `atb`, `varus`, `fora`, `auchan`; `novus` & `metro` documented as blocked).
- Comprehensive `pytest` test suite (normalization, GTIN, dedup, conflicts, SQLite/FTS5, licensing, security) + independent Ukrainian benchmark basket.

### Milestone 2 — Offline Ukrainian Catalog & Scanner in Flutter (Stage 2)
- Integrate SQLite + FTS5 (`UAFoodDB`) into Flutter (`SearchProductsUseCase`, `SearchProductByBarcodeUseCase`).
- Bundle initial verified `public` UAFoodDB inside APK assets with automatic versioned extraction.
- Ukrainian query normalization (apostrophes, decimal commas/dots, case, synonyms, transliteration, pagination, non-blocking UI).
- Barcode validation (GTIN check digit) + configurable store weighted barcode rules + airplane-mode operation.
- Unique `applicationId` (`ua.opennutritracker.app`) for coexistence with upstream.

### Milestone 3 — Nutritional Accuracy, Provenance & Ukrainian Dishes (Stage 3)
- Deterministic `NutritionCalculator` (portion scaling, density volume conversion, kcal↔kJ, salt↔sodium, fiber/polyols/alcohol energy factors, cookware tare & cooked yield).
- Data trust status badges, source + verification date display, EFSA/WHO neutral E-additive reference, safe allergen "unknown" handling.
- Built-in Ukrainian dish browser & recipe variants.

### Milestone 4 — Updates, Privacy, Security & Offline OCR (Stages 4–5)
- Independent Ed25519-signed catalog update pipeline with manifest validation, archive-bomb/path-traversal guards, `PRAGMA integrity_check`, atomic swap, and rollback.
- Full encrypted personal backup & restore (including profile, settings, water, notes, optional photos) via SAF.
- Strict offline-only mode & Sentry disabled by default.
- Offline Ukrainian label OCR evaluation & implementation (or documented blocker with full manual editor).

### Milestone 5 — UX, Pixel Fold, Analytics & Garmin Health Connect (Stages 6–9)
- Ukrainian localization polish and Ukrainian region default.
- Adaptive dual-pane UI for Pixel Fold cover & unfolded screens.
- Product comparison, category alternatives, 7/14/30/90-day analytics with data completeness %.
- Garmin Venu 3 / Health Connect source selector & anti-double-counting.
- Ukrainian voice/text meal parser mapped to UAFoodDB.
- Final CI verification, security audit, and installable ARM64 APK release.
