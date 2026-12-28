# Changelog

All notable changes to **OpenNutriTracker UA** are documented in this file.
Upstream OpenNutriTracker history is preserved in Git (`upstream/main` up to `v2.7.0+69`).

## [Unreleased]

### Localization, Units & UI Polish
- **100% Ukrainian Localization Parity**: Translated all 81 missing keys and 7 untranslated English strings in `lib/l10n/intl_uk.arb` (1,115 / 1,115 keys with 100% ICU placeholder parity) and localized `_MacroTile` gram unit (`г`).
- **Ukrainian & English Locales Only**: Removed all other 14 ARB locale files and restricted `shippedLocales`, Android `locales_config.xml`, and iOS `CFBundleLocalizations` strictly to `uk` (Українська) and `en` (English).
- **Ukrainian Metric Units Only**: Removed imperial (`oz`, `fl oz`, `ft/in`, `lbs`, `st`) and `kJ` unit selectors from Settings and Onboarding, defaulted `LocaleUnitDefaults` strictly to metric (`г`, `мл`, `см`, `кг`, `ккал`), and auto-normalized existing profiles on launch.
- **Home Screen Calorie Ring Fix**: Constrained and auto-scaled (`SizedBox(width: 128)` + `FittedBox(fit: BoxFit.scaleDown)`) the calorie counter and Ukrainian label (`залишилось ккал` / `ккал понад норму`) inside `DashboardWidget`'s `CircularPercentIndicator` so text never overflows outside the ring (verified with a Ukrainian widget test at 1.3x font scale).
- **Removed "Support OpenNutriTracker" & Play Billing**: Deleted `SupportScreen`, `TipJarCubit`, `TipStore`, `TipEntity`, related ARB keys/tests, and removed `in_app_purchase*` dependencies from `pubspec.yaml` (eliminating Google Play Billing SDK & permission from the APK).

### Security & Privacy Hardening
- **Complete Removal of Trackers & Error Reporting**: Removed `sentry_flutter` SDK (Dart & native Android), `sentry_config.dart`, `Env.sentryDns`, all `Sentry.*` calls, onboarding anonymous-data opt-in checkbox, Settings crash-report toggle, and `mailto:` error-reporting dialog.
- **Background Network Elimination**: Removed startup/resume Google Play Billing polling (`TipJarCubit`), disabled Supabase `autoRefreshToken`, and blocked background Open Food Facts hydration/refresh for UAFoodDB products and Offline-Only mode in `MealDetailBloc`.
- **Android & Logcat Hardening**: Added `android:usesCleartextTraffic="false"` and `network_security_config.xml` (HTTPS + system CAs only), disabled `LoggerConfig` output in release builds (`Level.OFF`) to prevent health/search leaks into Android `logcat`, and added an automated zero-tracker & hardening gate in `.github/workflows/ua-security.yml`.

### Added
- **Baseline & CI**: Forked upstream `v2.7.0` (`5048a9b5`), added GitHub Actions workflows (`ua-flutter-ci.yml`, `ua-android-apk.yml`, `ua-fooddb-ci.yml`, `ua-catalog-build.yml`, `ua-security.yml`), comprehensive architecture/licensing/schema docs in `docs/`, and Termux helper scripts in `scripts/`.
- **UAFoodDB Python ETL (`tools/fooddb/`)**: Normalized 28-table/view SQLite 3 + FTS5 schema (`unicode61 remove_diacritics 0`), Ukrainian text/apostrophe/decimal/synonym normalization, GTIN checksum & store weighted-barcode validation, USDA FoodData Central (CC0-1.0), Open Food Facts Ukraine Parquet extractor (ODbL-1.0), German BLS 4.0 adapter, local-only Ukrainian supermarket parsers (`silpo`, `atb`, `varus`, `fora`, `auchan`, strictly blocked from `public` builds), 33 deterministic Ukrainian dishes calculated from USDA CC0 ingredients, deduplication & source conflict tracking, JSON/Markdown quality reports, and latency/Top-5 benchmark suite.
- **Bundled Offline UAFoodDB Catalog (`assets/fooddb/uafooddb.sqlite.gz`)**: 5.78 MiB compressed SQLite + FTS5 database containing **7,041 products**, **6,888 unique verified GTIN barcodes**, **4,823 Ukrainian-named products**, **99 UA-mapped USDA basics**, and **33 Ukrainian dishes** (measured Top-5 hit rate 100% on 28 Ukrainian control queries, barcode p95 = 0.007 ms, text search p95 = 1.12 ms).
- **Flutter UAFoodDB Integration & UI**:
  - `UAFoodDbDataSource`, `UATextNormalizer`, `UAOfflineModeController`, and `UACatalogUpdater` (Ed25519 + SHA-256 + gzip bomb cap + `PRAGMA integrity_check` + atomic swap/rollback).
  - Offline-first search & barcode resolution wired into `SearchProductsUseCase` and `SearchProductByBarcodeUseCase`.
  - `UAFoodDbSettingsScreen` (Offline-Only switch, live SQLite counts, integrity check, license attribution, built-in Ukrainian dishes explorer) linked from Settings & Food Sources.
  - `UAFoodDbDetailCard` on `MealDetailScreen` (trust status badge, source + date, explicit unknown-allergen warning, EFSA/WHO E-additives, ingredients, recipe breakdown) and offline side-by-side `UAProductCompareSheet`.
- **Deterministic Nutrition Calculator (`NutritionCalculator`)**: EU 1169/2011 energy rules (including fiber/polyols/alcohol), density `ml <-> g`, `kcal <-> kJ`, `salt <-> sodium`, cookware tare & cooked yield, preserving `NULL != 0`.
- **Encrypted Full Backups (`EncryptedBackupCodec`)**: Optional AES-256-GCM + PBKDF2-HMAC-SHA256 (210,000 iterations) `.ontua.enc` backup export/import integrated into `ExportImportDialog` while retaining full compatibility with plain `.zip` backups.
- **Analytics & Pixel Fold UX**: Adaptive Material 3 `NavigationRail` on unfolded screens (`width >= 600dp`), 14-day Trends range option, and data completeness % + tracked-days-only macro/kcal averages.
- **Android Packaging & Garmin Venu 3**: Unique `applicationId "ua.opennutritracker.app"` for side-by-side installation and Garmin Venu 3 -> Health Connect anti-double-counting guidance.
