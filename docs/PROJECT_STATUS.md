# OpenNutriTracker UA — Project Status

**Last Updated**: 2026-12-27
**Repository**: `https://github.com/korshunov-olexiy/OpenNutriTracker-UA`
**Active Branch**: `dev/ua-adaptation`
**Upstream Base**: `simonoppowa/OpenNutriTracker` `v2.7.0` (`5048a9b57f4ab08b17699af556c280f7f058e07c`)
**Workspace**: `$HOME/projects/OpenNutriTracker-UA`

## Stage Overview

| Stage | Scope | Status | Notes |
|---|---|---|---|
| **Stage 0: Baseline** | Clone, audit, fork, remotes, CI/APK baseline, docs, Termux scripts | `VERIFIED` | Upstream `v2.7.0` (`5048a9b5`) audited; fork created; `UA Flutter CI` (`52156697912`) & `UA Android APK Build` (`52156697904`) passed |
| **Stage 1: UAFoodDB** | Schema, Python ETL (`tools/fooddb`), USDA + OFF Parquet + UA stores (`local_only`) + 33 UA dishes, SQLite+FTS5 build & benchmark | `VERIFIED` | 23/23 pytest PASS locally & CI (`52161239947`); Security CI PASS (`52161239882`); `UA Catalog Build` (`52161239803`) built full (14,929 products / 6,888 barcodes, 14.49 MiB `.gz`) & bundled (7,041 products / 6,888 barcodes, 5.78 MiB `.gz`), 100% Top-5 hit rate (28/28), barcode p95 = 0.007ms, text p95 = 1.12ms |
| **Stage 2: Local Catalog in Flutter** | SQLite+FTS5 integration, 5.78 MiB real bundled DB, UA search, barcode lookup, offline mode, Settings UI | `IMPLEMENTED` | Real 7,041-product / 6,888-barcode catalog bundled in `assets/fooddb/uafooddb.sqlite.gz`; `UAFoodDbSettingsScreen`, `FoodSourcesScreen` & `SearchProductsUseCase`/`SearchProductByBarcodeUseCase` wired; pending final CI test verification |
| **Stage 3: Accuracy & UA Dishes** | Deterministic calculator, trust badges, allergens/EFSA additives, 33 UA dishes, product passport card | `IMPLEMENTED` | `NutritionCalculator` (EU 1169/2011, density, tare, yield), 33 deterministic UA dishes, `UAFoodDbDetailCard` (trust badge, source/date, explicit unknown-allergen warning, EFSA/WHO E-additives) |
| **Stage 4: Offline OCR** | Research & local Ukrainian label OCR / manual fallback | `BLOCKED` | Documented in ADR-007: ML Kit lacks reliable Cyrillic table OCR and 16KB-aligned ARM64 Tesseract FFI needs dedicated NDK build; full manual product creation preserved with zero fake stub |
| **Stage 5: Updates & Privacy** | Signed catalog updates, AES-256-GCM encrypted backup, strict offline-only mode, security tests | `IMPLEMENTED` | `UACatalogUpdater` (Ed25519 + SHA-256 + integrity_check + rollback), `EncryptedBackupCodec` (AES-256-GCM + PBKDF2 210k), `UAOfflineModeController` UI & unit tests |
| **Stage 6: UX & Analytics** | UA localization, Pixel Fold dual-screen adaptive rail, offline product comparison, 7/14/30/90d + completeness % | `IMPLEMENTED` | Adaptive `NavigationRail` (>=600dp), unique `applicationId ua.opennutritracker.app`, `UAProductCompareSheet`, 14d window + `dataCompletenessStats` (excludes empty days) |
| **Stage 7: Garmin Venu 3 / Health Connect** | Source selection, UUID deduplication, active energy compensation slider | `IMPLEMENTED` | Audited upstream `HealthConnectWorkoutReader.kt` & `ImportWorkoutsUsecase` (UUID dedup, deletion tombstones, concurrency lock, Careau 2021 compensation slider) + Garmin Venu 3 guidance on `HealthSyncScreen`; physical device test pending |
| **Stage 8: Optional Local AI / Voice** | Ukrainian voice/text parser mapped to UAFoodDB | `NOT_STARTED` | Upstream `speech_to_text` & optional BYOK AI preserved; dedicated offline UA phrase parser deferred |
| **Stage 9: Release** | Full test suite, license & security checks, final ARM64 APK, SHA-256 & final report | `IN_PROGRESS` | Triggering final CI + ARM64 APK build with full bundled UAFoodDB |

## Resume Instructions for Next AI Session

1. Work inside `$HOME/projects/OpenNutriTracker-UA` on branch `dev/ua-adaptation`.
2. Read `docs/PROJECT_STATUS.md`, `docs/FEATURE_AUDIT.md`, and `docs/DECISIONS.md`.
3. Verify environment with `scripts/doctor-termux.sh` or MCP `dev_command(action="env_check")`.
4. Never mark any stage `VERIFIED` without executed tests and recorded artifacts.
