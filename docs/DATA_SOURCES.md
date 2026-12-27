# OpenNutriTracker UA — Data Sources Audit

Last live verification: **2026-12-27** (executed directly from Termux).

## 1. Public Open-License Sources (Eligible for Public APK / GitHub Releases)

| Source | Endpoint / Bulk Export | License | Live Status (2026-12-27) | Role in UAFoodDB |
|---|---|---|---|---|
| **Open Food Facts** | `https://huggingface.co/datasets/openfoodfacts/product-database/resolve/main/food.parquet` (7.90 GB, `Accept-Ranges: bytes`) | ODbL-1.0 (DB) / DbCL-1.0 (contents) | **HTTP 200** (Parquet bulk export live; note: anonymous `world.openfoodfacts.org/api/v2/search` returns HTTP 503 login gate directing bots/researchers to bulk data) | Packaged products sold in Ukraine (`countries_tags` contains `en:ukraine`, `uk` names/ingredients, Ukrainian brands, `482` prefix as secondary signal only) |
| **USDA FoodData Central — SR Legacy** | `https://fdc.nal.usda.gov/fdc-datasets/FoodData_Central_sr_legacy_food_json_2018-04.zip` (13.4 MB) | CC0 1.0 Public Domain | **HTTP 200** | Reference basic foods (vegetables, fruits, grains, legumes, meat, fish, eggs, nuts, seeds, dairy) with complete macro + micronutrient profiles |
| **USDA FoodData Central — Foundation Foods** | `https://fdc.nal.usda.gov/fdc-datasets/FoodData_Central_foundation_food_json_2025-04-24.zip` (462 KB) | CC0 1.0 Public Domain | **HTTP 200** | Modern analytical reference basic foods with detailed nutrients and portions |
| **German BLS 4.0 (Max Rubner-Institut)** | `https://blsdb.de/download` (DOI: `10.25826/Data20251217-134202-0`) | CC BY 4.0 | **Verified** (via upstream OpenNutriTracker-Backend) | Authoritative European reference nutrition table (~7,100 foods), optional secondary reference with mandatory MRI attribution |
| **Curated Ukrainian Dishes** | Deterministic calculations from USDA/BLS reference ingredients | GPL-3.0 / CC0 ingredients | **Local ETL** | 30+ traditional Ukrainian dishes with multiple recipe variants, transparent ingredient weights, raw/cooked yields, zero fabricated numbers |

## 2. Ukrainian Supermarket Candidate Audit (Strict `local_only` / Non-Redistributable Until Permission Confirmed)

Per project policy:
- Never bypass CAPTCHA, Cloudflare challenges, Akamai WAF, or authentication.
- Never bundle proprietary store data into public APK or GitHub Releases without confirmed redistribution permission.
- All store adapters are isolated in `local_only` mode, disabled by default in public catalog builds.

| Store | Domain | `robots.txt` (2026-12-27) | Sitemap / Structured Data Audit | Technical & Legal Status | Default State |
|---|---|---|---|---|---|
| **Сільпо** | `silpo.ua` | **HTTP 200** — allows `/product/*`; disallows `/cart`, `/checkout`, `/account`, `/rfi/`, `/detail/`, `/auth` | `https://silpo.ua/all-sitemaps.xml` (**HTTP 200**, per-category sitemaps e.g. 3,253 dairy items). Sample product page (**HTTP 200**) exposes JSON-LD `schema.org/Product` + `BreadcrumbList` + embedded `<script id="xProduct">` with `generalInfo` (brand, country), `nutrient` (kcal/kJ, proteins, fats, carbs per 100g), `composition`, `ingredients`, `displayRatio` (net weight). Internal `externalProductId` is NOT a GTIN. | Adapter implemented for `local_only` personal ETL with rate limiting & checkpoints. **Redistribution NOT permitted** without written permission from ТОВ «СІЛЬПО-ФУД». | `local_only` (disabled for public builds) |
| **АТБ** | `www.atbmarket.com` | **HTTP 200** — `Allow: /catalog/*`, `Allow: /product/*`, `Sitemap: https://www.atbmarket.com/sitemap.xml` | `sitemap.xml` returned **HTTP 403** (Cloudflare/Yii bot protection). Parser supports extracting nutrition facts embedded inside Ukrainian composition/description text when provided local HTML/snapshots. | **Blocked for live automated crawling** (HTTP 403). Never bypasses protection. Parser works on user-supplied/cached snapshots in `local_only` mode. | `local_only` (live crawl disabled) |
| **Varus** | `varus.ua` | **HTTP 200** — `Sitemap: https://varus.ua/sitemap-index.xml` | `sitemap-index.xml` returned **HTTP 404** (Magento store). | Adapter stub + structured HTML/JSON-LD parser (`local_only`); sitemap discovery currently 404. | `local_only` (disabled) |
| **Novus** | `novus.online` | **HTTP 301** → `novus.zakaz.ua/uk/` → **HTTP 403** Cloudflare Managed Challenge (`cf-mitigated: challenge`) | Gated by Cloudflare anti-bot challenge. | **BLOCKED_ANTIBOT**. Strictly disabled; no bypass attempted. | `disabled` (`BLOCKED_ANTIBOT`) |
| **Фора** | `fora.ua` | **HTTP 200** — allows product pages; `Sitemap: https://fora.ua/sitemap.xml` | `sitemap.xml` returned **HTTP 200** (476 B sitemap index). | Adapter implemented (`local_only`, Fozzy Group ecosystem similar to Silpo). Redistribution not confirmed. | `local_only` (disabled for public builds) |
| **Ашан** | `auchan.ua` | **HTTP 200** — `Sitemap: https://auchan.ua/media/sitemap_ua.xml` | `sitemap_ua.xml` returned **HTTP 200**. | Adapter implemented (`local_only`, JSON-LD `schema.org/Product` parser). Redistribution not confirmed. | `local_only` (disabled for public builds) |
| **Metro** | `www.metro.ua` | **HTTP 403** Akamai WAF ("ARE YOU LOST?") | Blocked at WAF level even for `robots.txt`. | **BLOCKED_WAF**. Strictly disabled; no bypass attempted. | `disabled` (`BLOCKED_WAF`) |

## 3. Provenance & Trust Hierarchy

When multiple sources report values for the same product, conflict resolution operates per-nutrient (preserving conflict history in `source_records`), ordered by trust tier:
1. Verified current product label (`verified_label`)
2. Official manufacturer specification (`manufacturer`)
3. Verified Open Food Facts record (`off_verified`)
4. Confirmed retailer record (`retailer_verified`, `local_only` builds)
5. Reference nutrition tables (`reference_usda`, `reference_bls`)
6. Unverified community/imported record (`unverified`)
7. Calculated / estimated value (`calculated` / `estimated`)
