# UAFoodDB Quality Report — v2026.12.27

- **Schema Version**: `1.0.0`
- **Distribution Scope**: `public`
- **Built At (UTC)**: `2026-12-27T19:41:47Z`
- **SQLite Size**: `67,293,184` bytes (64.18 MiB)
- **Compressed Size**: `15,197,011` bytes (14.49 MiB)
- **SQLite SHA-256**: `461199b362e4ed27ae752ac75bfa5925f3d189cc4b0b1fcd4dfd1a65657befc1`

## Coverage Metrics

| Metric | Count |
|---|---:|
| Total products | 14,929 |
| Unique verified GTIN barcodes | 6,888 |
| Products with verified barcode | 6,888 |
| Products without barcode | 8,041 |
| Products with Ukrainian name | 4,823 |
| Products with full macros (P/F/C) | 14,581 |
| Products with kcal | 14,728 |
| Products with ingredients | 2,357 |
| Products with allergens | 1,003 |
| Products with sugars | 11,406 |
| Products with salt/sodium | 12,787 |
| Products with fiber | 9,066 |
| Products with micronutrients | 12,951 |
| Ukrainian recipes | 33 |
| Merged duplicates | 155 |
| Source conflicts recorded | 1,497 |
| Rejected records | 183 |

## Products by Source

| Source | Products |
|---|---:|
| `usda_sr_legacy` | 7,731 |
| `openfoodfacts` | 6,923 |
| `usda_foundation` | 329 |
| `ua_recipes` | 33 |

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
