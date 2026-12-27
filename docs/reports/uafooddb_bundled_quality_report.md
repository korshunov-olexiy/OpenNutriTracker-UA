# UAFoodDB Quality Report — v2026.12.27

- **Schema Version**: `1.0.0`
- **Distribution Scope**: `public`
- **Built At (UTC)**: `2026-12-27T19:42:17Z`
- **SQLite Size**: `22,679,552` bytes (21.63 MiB)
- **Compressed Size**: `6,059,492` bytes (5.78 MiB)
- **SQLite SHA-256**: `db27a4d9f980815089c2518a7a72396d2d2b568f8a66d5f0262904e1065dc040`

## Coverage Metrics

| Metric | Count |
|---|---:|
| Total products | 7,041 |
| Unique verified GTIN barcodes | 6,888 |
| Products with verified barcode | 6,888 |
| Products without barcode | 153 |
| Products with Ukrainian name | 4,823 |
| Products with full macros (P/F/C) | 6,731 |
| Products with kcal | 6,878 |
| Products with ingredients | 2,357 |
| Products with allergens | 1,003 |
| Products with sugars | 5,459 |
| Products with salt/sodium | 5,010 |
| Products with fiber | 1,849 |
| Products with micronutrients | 5,090 |
| Ukrainian recipes | 33 |
| Merged duplicates | 155 |
| Source conflicts recorded | 1,497 |
| Rejected records | 183 |

## Products by Source

| Source | Products |
|---|---:|
| `openfoodfacts` | 6,923 |
| `usda_sr_legacy` | 85 |
| `ua_recipes` | 33 |
| `usda_foundation` | 14 |

## Rejection Reasons

| Reason | Count |
|---|---:|
| `added_sugars_exceed_sugars` | 140 |
| `macros_exceed_100g` | 15 |
| `sugars_exceed_carbs` | 12 |
| `negative_nutrient` | 10 |
| `saturated_fat_exceeds_fat` | 7 |
| `energy_exceeds_physical_max` | 3 |
| `carbs_exceed_100g` | 2 |
| `salt_exceeds_100g` | 2 |
| `proteins_exceed_100g` | 1 |
| `fat_exceeds_100g` | 1 |

## Licenses & Attribution

- **CC0-1.0** (redistributable=True): U.S. Department of Agriculture, Agricultural Research Service — FoodData Central (CC0 1.0).
- **GPL-3.0** (redistributable=True): OpenNutriTracker UA curated Ukrainian dishes calculated deterministically from CC0/CC-BY reference ingredients.
- **ODbL-1.0** (redistributable=True): Open Food Facts contributors (https://world.openfoodfacts.org/), ODbL 1.0 / DbCL 1.0.
