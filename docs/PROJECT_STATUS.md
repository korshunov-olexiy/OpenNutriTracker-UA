# OpenNutriTracker UA — Project Status

**Last Updated**: 2026-12-27
**Repository**: `https://github.com/korshunov-olexiy/OpenNutriTracker-UA`
**Active Branch**: `dev/ua-adaptation`
**Upstream Base**: `simonoppowa/OpenNutriTracker` `v2.7.0` (`5048a9b57f4ab08b17699af556c280f7f058e07c`)
**Workspace**: `$HOME/projects/OpenNutriTracker-UA`

## Stage Overview

| Stage | Scope | Status | Notes |
|---|---|---|---|
| **Stage 0: Baseline** | Clone, audit, fork, remotes, CI/APK baseline, docs, Termux scripts | `VERIFIED` | Upstream `v2.7.0` (`5048a9b5`) audited; fork created; `UA Flutter CI` (`52156697912`) & `UA Android APK Build` (`52156697904`) both succeeded |
| **Stage 1: UAFoodDB** | Schema, Python ETL (`tools/fooddb`), USDA + OFF + UA stores + UA dishes, SQLite+FTS5 build & benchmark | `TESTED` | 23/23 pytest PASS locally & in CI (`52159550194`); Security CI PASS (`52159550224`); real USDA+33 UA dishes SQLite built (8,006 products, text p95 = 5.42ms); full OFF Parquet CI build triggered |
| **Stage 2: Local Catalog in Flutter** | SQLite+FTS5 integration, bundled DB, UA search, barcode lookup, offline mode | `IMPLEMENTED` | `UAFoodDbDataSource`, `UATextNormalizer`, `UAOfflineModeController` wired into `SearchProductsUseCase`, `SearchProductByBarcodeUseCase` & `locator.dart`; bundled `assets/fooddb/uafooddb.sqlite.gz`; Flutter tests & CI triggered |
| **Stage 3: Accuracy & UA Dishes** | Deterministic calculator, trust indicators, allergens/additives, 33 UA recipes | `IMPLEMENTED` | `NutritionCalculator` (EU 1169/2011, density, cookware tare, yield) + 33 deterministic UA dishes + unit tests implemented |
| **Stage 4: Offline OCR** | Research & local Ukrainian label OCR / manual fallback | `NOT_STARTED` | Manual entry preserved; Tesseract `ukr.traineddata` evaluation pending |
| **Stage 5: Updates & Privacy** | Signed catalog updates, encrypted full backup, strict offline mode, security tests | `IN_PROGRESS` | `UACatalogUpdater` (Ed25519 + SHA-256 + integrity_check + rollback) & `UAOfflineModeController` implemented & tested |
| **Stage 6: UX & Analytics** | UA l10n polish, Pixel Fold dual-screen adaptive UI, comparison, 7/14/30/90d analytics | `IN_PROGRESS` | Adaptive `NavigationRail` for unfolded Pixel Fold (>=600dp) & unique `applicationId ua.opennutritracker.app` implemented |
| **Stage 7: Garmin Venu 3 / Health Connect** | Source selection, deduplication, active vs total energy verification | `NOT_STARTED` | — |
| **Stage 8: Optional Local AI / Voice** | Ukrainian voice/text parser mapped to UAFoodDB | `NOT_STARTED` | — |
| **Stage 9: Release** | Full test suite, license & security checks, ARM64 APK, release notes | `NOT_STARTED` | — |

## Resume Instructions for Next AI Session

1. Work inside `$HOME/projects/OpenNutriTracker-UA` on branch `dev/ua-adaptation`.
2. Read `docs/PROJECT_STATUS.md`, `docs/FEATURE_AUDIT.md`, and `docs/DECISIONS.md`.
3. Verify environment with `scripts/doctor-termux.sh` or MCP `dev_command(action="env_check")`.
4. Never mark any stage `VERIFIED` without executed tests and recorded artifacts.
