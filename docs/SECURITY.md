# OpenNutriTracker UA — Security Architecture

## 1. Threat Model & Mitigations

| Threat | Mitigation |
|---|---|
| **SQL Injection (search / ETL)** | Parameterized SQLite statements everywhere; FTS5 user queries sanitized into safe quoted tokens before `MATCH`. |
| **Tampered Catalog Update** | Manifest requires SHA-256 + Ed25519 digital signature verified against trusted public key embedded in app; private keys never stored in Git. |
| **Archive Bombs / Path Traversal** | Zip/gzip extraction enforces strict maximum uncompressed size, file count limit, and canonical path containment checks before writing. |
| **Corrupted SQLite Database** | Every downloaded/generated catalog undergoes `PRAGMA integrity_check`, schema version verification (`PRAGMA user_version`), required-table validation, and atomic rename with automatic rollback to the previous catalog on any error. |
| **Personal Data Loss During Catalog Update** | UAFoodDB lives in a separate read-only file (`uafooddb.sqlite`), isolated from AES-256 encrypted Hive personal boxes. |
| **Malicious / Invalid URLs** | Strict `https://` allowlist and `normalizeWebUrl` validation; no `file://`, `javascript:`, or cleartext endpoints for catalog updates. |
| **Malformed JSON / Payloads** | Schema validation and defensive parsing in both Python ETL and Dart backup/manifest readers. |
| **Secret Leakage** | `.env`, keystores (`*.jks`, `*.keystore`), `key.properties`, and private Ed25519 keys are gitignored; CI workflows never print secrets and run automated secret-pattern checks. |
| **Android Exported Surface** | Only `MainActivity` (launcher + Health Connect rationale) and `ViewPermissionUsageActivity` (protected by `START_VIEW_PERMISSION_USAGE`) are exported. Notification receivers and widget receiver are `exported="false"`. |
| **Cleartext Traffic / MITM** | `android:usesCleartextTraffic="false"` and `android/app/src/main/res/xml/network_security_config.xml` (`cleartextTrafficPermitted="false"`, system CAs only) prevent cleartext HTTP traffic and untrusted user MITM CAs in release builds. |
| **Trackers & Crash Telemetry** | `sentry_flutter` and all crash/error reporting flows are completely removed; enforced on every push by `UA Security Checks` CI. Release builds disable `logcat` output (`LoggerConfig`) to prevent personal health/search data leakage. |
| **Background Network Hygiene** | Disabled startup Google Play Billing polling (`TipJarCubit.start`/`watchAppResumes`), disabled Supabase `autoRefreshToken`, and guarded `MealDetailBloc` against background OFF fetches for UAFoodDB items or Offline-Only mode. |

## 2. APK Release Signing Policy

- Debug builds are clearly labeled (`debug`) and never presented as release builds.
- Release builds in GitHub Actions require configured repository secrets (`ANDROID_KEYSTORE_BASE64`, `ANDROID_KEYSTORE_PASSWORD`, `ANDROID_KEY_ALIAS`, `ANDROID_KEY_PASSWORD`). If missing, release builds fail explicitly rather than falling back to debug keys.
- Never generate ephemeral random release keys (which would break in-place updates and risk losing user data).

### Creating a Persistent Release Keystore (Offline on User Device)

```sh
keytool -genkeypair -v \
  -keystore opennutritracker-ua-release.jks \
  -keyalg RSA -keysize 4096 -validity 10000 \
  -alias opennutritracker-ua
```

Store the `.jks` file and passwords securely offline (e.g., encrypted password manager) and upload base64-encoded keystore to GitHub Actions secrets only when ready for signed releases.
