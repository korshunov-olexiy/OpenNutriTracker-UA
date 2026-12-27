# OpenNutriTracker UA — Build & CI Guide

## 1. Upstream Toolchain Versions (Audited from `v2.7.0`)

- **Flutter**: `3.44.6` (`.fvmrc`)
- **Dart SDK**: `>=3.11.0 <4.0.0`
- **JDK**: Java 17 (Zulu / Temurin)
- **Android Gradle Plugin (AGP)**: `8.12.1`
- **Kotlin**: `2.2.20`
- **Gradle**: `8.14`
- **Android SDK**: `compileSdk 36`, `targetSdk 36`, `minSdk 26`
- **Target ABI**: `arm64-v8a` (Google Pixel Fold 2023 / Android 17) or `universal`

## 2. Building via GitHub Actions from Termux

Do not install Flutter/Android SDK locally in Termux. Trigger cloud builds using the helper scripts:

```sh
# 1. Verify Termux environment & gh auth
sh scripts/doctor-termux.sh

# 2. Trigger GitHub Actions Android APK build for current branch/commit, watch, download & verify SHA-256
sh scripts/build-github.sh

# 3. Download a specific workflow run's APK artifact
sh scripts/download-apk.sh <RUN_ID>
```

## 3. GitHub Actions Workflows

| Workflow | File | Purpose |
|---|---|---|
| **UA Flutter CI** | `.github/workflows/ua-flutter-ci.yml` | `flutter pub get`, `gen-l10n`, `build_runner`, `flutter analyze`, `flutter test`, bundled SQLite integrity check |
| **UA Android APK Build** | `.github/workflows/ua-android-apk.yml` | ARM64 or universal APK build (debug or signed release), SQLite verification, SHA-256, `build-report.json`, artifact upload |
| **UA FoodDB ETL CI** | `.github/workflows/ua-fooddb-ci.yml` | Python 3.12+ ETL unit/security/schema tests (`pytest`), fixture SQLite+FTS5 build & quality report check |
| **UA Catalog Build** | `.github/workflows/ua-catalog-build.yml` | Heavyweight ETL job on GitHub runner (streams Open Food Facts Parquet + USDA FDC + curated UA dishes → compressed signed catalog artifact) |
| **UA Security Checks** | `.github/workflows/ua-security.yml` | Secret-leak scan, workflow permission check, SQLite/archive security tests |

## 4. Building UAFoodDB Locally in Termux

```sh
cd tools/fooddb
python3 -m pip install -e ".[dev]"
python3 -m fooddb doctor
python3 -m fooddb build --profile public --output ../../build/fooddb
python3 -m fooddb verify --db ../../build/fooddb/uafooddb.sqlite
python3 -m fooddb benchmark --db ../../build/fooddb/uafooddb.sqlite
```
