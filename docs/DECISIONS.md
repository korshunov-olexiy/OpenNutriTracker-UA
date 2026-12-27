# OpenNutriTracker UA — Architecture Decision Records (ADRs)

## ADR-001: Keep Flutter + Upstream Clean Architecture + Encrypted Hive for Personal Data
- **Decision**: Retain Flutter 3.44.6, BLoC, GetIt, and AES-256 `hive_ce` for all personal user data.
- **Rationale**: Upstream `v2.7.0` is mature, actively tested, and already implements 14 encrypted Hive boxes, calendar diary, recipes, Health Connect, widgets, and speech-to-text. Replacing the framework or personal storage would introduce regression risk and break upstream compatibility.

## ADR-002: Separate Read-Only SQLite + FTS5 Database for UAFoodDB
- **Decision**: Store the Ukrainian food catalog in a standalone SQLite 3 database (`uafooddb.sqlite`) with FTS5, completely separate from Hive personal storage.
- **Rationale**: Enables independent signed catalog updates without risking personal diary data, supports sub-50ms indexed barcode lookups and FTS5 Ukrainian full-text search without loading the catalog into RAM, and avoids mutating historical diary snapshots.

## ADR-003: Flutter SQLite Driver Choice
- **Decision**: Use `sqlite3` + `sqlite3_flutter_libs` (or `sqflite` with FTS5 verification; specifically `sqlite3` + `sqlite3_flutter_libs` guarantees a modern SQLite build with FTS5 compiled in across all Android ARM64 devices and runs identically on Linux CI `flutter test` via `libsqlite3`).
- **Evaluation criteria**:
  - Compatible with Flutter 3.44.6 / Dart 3.11+
  - Android ARM64 (`arm64-v8a`, 16 KB page-aligned native `.so`)
  - Guaranteed FTS5 support regardless of OEM Android SQLite build
  - Full isolate support (`Isolate.run` / worker isolate so UI never blocks)
  - MIT license, zero telemetry, small APK delta (~1.2 MB compressed for arm64-v8a)

## ADR-004: Strict Public vs Local-Only Licensing Separation in UAFoodDB
- **Decision**: Enforce `--profile public` vs `--profile local_only` at ETL export time and CI verification.
- **Rationale**: Supermarket websites (`silpo.ua`, `atbmarket.com`, `fora.ua`, `auchan.ua`, `varus.ua`) do not grant open redistribution licenses; `novus.online` and `metro.ua` block automated access with Cloudflare/Akamai WAF. Public APK builds bundle strictly open-license datasets (USDA CC0, Open Food Facts ODbL-1.0, optional BLS 4.0 CC BY 4.0, curated deterministic UA recipes).

## ADR-005: Unique Android `applicationId`
- **Decision**: Use `ua.opennutritracker.app` for OpenNutriTracker UA (`full` flavor) while preserving Kotlin package namespace (`com.opennutritracker.ont.opennutritracker`) so native Kotlin sources (`MainActivity`, `CalorieWidgetProvider`, `HealthConnectWorkoutReader`) remain cleanly maintainable against upstream.
- **Rationale**: Allows side-by-side installation with upstream OpenNutriTracker on Pixel Fold without breaking Health Connect or widget receivers.

## ADR-006: Ed25519 Signed Catalog Updates
- **Decision**: Require both SHA-256 integrity hash AND Ed25519 cryptographic signature verified against an embedded public key for remote catalog updates. Private signing keys are never stored in Git.
- **Rationale**: SHA-256 alone protects against transport corruption, not supply-chain tampering.

## ADR-007: Offline Ukrainian Label OCR (Stage 4 Honest Assessment)
- **Decision**: Do not ship a fake or cloud-dependent OCR stub claiming offline Ukrainian OCR. Preserve full manual custom-product creation (`EditMealScreen`) and upstream optional BYOK photo interpretation (disabled by default in Offline-Only mode), and document local Tesseract (`ukr.traineddata`, ~14 MiB + native ARM64 `libtesseract.so` / `libleptonica.so` FFI build) as a dedicated future native module.
- **Rationale**: Google ML Kit Latin text recognition does not reliably recognize Cyrillic/Ukrainian nutrition tables (`Б/Ж/В`, `кДж/ккал`, `сіль`, `насичені жири`), and unverified third-party Flutter Tesseract plugins carry outdated Android NDK / 16 KB page-size alignment risks on Android 17 ARM64.

## ADR-008: Password-Protected Encrypted Local Backups (`.ontua.enc`)
- **Decision**: Wrap the canonical OpenNutriTracker JSON+photos zip backup in an optional authenticated AES-256-GCM container derived via PBKDF2-HMAC-SHA256 (210,000 iterations, random 16-byte salt, random 12-byte nonce, AAD-bound binary header `ONTUA1`).
- **Rationale**: Protects sensitive personal diary, weight log, and meal photos when exported via Android SAF / cloud storage while retaining 100% backward compatibility with plain upstream `.zip` backups.
