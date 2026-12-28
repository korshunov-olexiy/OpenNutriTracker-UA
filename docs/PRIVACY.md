# OpenNutriTracker UA — Privacy Policy & Guarantees

## Core Privacy Commitments

1. **Local-First Storage**: All personal data (profile, food diary, custom products, recipes, weight log, water intake, fasting records, notes, photos) is stored exclusively on the user's device inside AES-256 encrypted Hive boxes (`flutter_secure_storage` key).
2. **Zero Mandatory Registration**: No account, email, phone number, or cloud sync is required.
3. **Zero Advertising, Zero Trackers & Zero Crash Reporting**:
   - No ad SDKs, no marketing trackers, no behavioral analytics.
   - Upstream Sentry SDK (`sentry_flutter`), crash reporting, error-report email flow, onboarding telemetry opt-in, and startup Google Play Billing checks have been **completely removed from source code and the compiled APK** (enforced automatically by `UA Security Checks` CI).
   - Release builds disable `logcat` diagnostic output (`Logger.root.level = Level.OFF`) so food searches, barcodes, weights, and notes never leak to Android system logs.
4. **Offline-Only Mode**:
   - All primary features — UAFoodDB Ukrainian product search, barcode scanning of bundled/cached products, food diary, recipes, analytics, and local backups — operate 100% offline.
   - Enabling **Offline-Only Mode** blocks all optional external HTTP requests (Open Food Facts remote lookup, Supabase backend, catalog update checks).
5. **Minimal Health Connect Permissions**:
   - Health Connect integration (for Garmin Venu 3 via Garmin Connect) is strictly opt-in and never requested on first launch.
   - Read-only permissions; nothing is uploaded to external servers.
6. **Zero Dependencies on Authoritarian-State Services**:
   - No APIs, CDNs, SDKs, or datasets from Russia, Belarus, China, or other authoritarian states.
7. **OCR & Photos**:
   - Label photos and meal photos stay strictly on-device and are never transmitted externally without explicit user action.
8. **Android Backup Hygiene**:
   - `android:allowBackup="false"`, `android:fullBackupContent="false"`, and restricted `data_extraction_rules.xml` prevent unintended cloud extraction of personal health logs. Users control their own encrypted backups via Android Storage Access Framework (SAF).
