# OpenNutriTracker UA — Data Licensing & Attribution

## 1. Application License

- **Upstream**: [OpenNutriTracker](https://github.com/simonoppowa/OpenNutriTracker) by Simon Oppowa and contributors, licensed under **GNU General Public License v3.0 (GPL-3.0)**.
- **OpenNutriTracker UA**: Preserves `LICENSE` (GPL-3.0) and full upstream authorship/git history.

## 2. Catalog Licensing Separation Policy

UAFoodDB enforces a **hard build-time separation** between two catalog profiles:

1. **`public` profile (APK bundled catalog & GitHub Releases)**:
   - May include **ONLY** datasets with verified open redistribution licenses:
     - **USDA FoodData Central** (SR Legacy & Foundation Foods) — **CC0 1.0 Universal (Public Domain)**
     - **Open Food Facts** — **Open Database License (ODbL-1.0)** for the database structure/compilation, **Database Contents License (DbCL-1.0)** for individual contents, and **CC BY-SA 3.0** for user-contributed images (note: UAFoodDB bundled SQLite does not redistribute copyrighted third-party product photos inside the APK).
     - **German BLS 4.0 (optional)** — **CC BY 4.0** (*Max Rubner-Institut (2025): Bundeslebensmittelschlüssel (BLS), Version 4.0 — Deutsche Nährstoffdatenbank. Karlsruhe. DOI: 10.25826/Data20251217-134202-0*).
     - **Curated Ukrainian Dishes & Synonym Dictionary** — Original deterministic recipes and linguistic tables authored for this project under **GPL-3.0 / CC BY-SA 4.0** (no copyrighted recipe prose copied).
   - **Hard Gate**: The SQLite exporter (`tools/fooddb`) refuses to include any record whose `source_licenses.redistribution_allowed != 1` when building with `--profile public`.

2. **`local_only` profile (Personal Local Import Only)**:
   - Intended exclusively for a user's own local ETL run on their own machine/Termux.
   - May include permitted personal imports from retailer adapters (`silpo`, `atb`, `fora`, `auchan`, `varus`) where redistribution rights are not confirmed.
   - Marked `distribution_scope = 'local_only'` in `catalog_metadata` and rejected by CI release workflows.

## 3. Mandatory Attribution Notice (Displayed in App & Manifest)

- Open Food Facts contributors — Database made available under ODbL 1.0 (`https://world.openfoodfacts.org/`).
- U.S. Department of Agriculture, Agricultural Research Service — FoodData Central (`https://fdc.nal.usda.gov/`), CC0 1.0.
- Max Rubner-Institut (when BLS 4.0 is included) — Bundeslebensmittelschlüssel (BLS) Version 4.0, CC BY 4.0, DOI `10.25826/Data20251217-134202-0`.
- EFSA / WHO — Reference values and food additive classifications where cited.

## 4. Prohibited Practices

- No mixing of incompatible licenses in a single public release artifact.
- No redistribution of retailer catalog exports without explicit written authorization.
- No ingestion of data from services/registries operated by Russia, Belarus, China, or other authoritarian states.
- No scraping behind CAPTCHAs, logins, or anti-bot gates.
