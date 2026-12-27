# UAFoodDB — Python ETL Pipeline (`tools/fooddb`)

Offline-first Ukrainian food catalog generator for **OpenNutriTracker UA**.

## Quick Start

```sh
python3 -m pip install --no-build-isolation -e tools/fooddb
python3 -m fooddb doctor
python3 -m fooddb sources
python3 -m fooddb build --profile public --fetch --output build/fooddb
python3 -m fooddb verify --db build/fooddb/uafooddb.sqlite --profile public
python3 -m fooddb benchmark --db build/fooddb/uafooddb.sqlite
```

## Licensing Separation

- `--profile public`: **Only** verified open-license sources (`USDA FoodData Central` CC0-1.0, `Open Food Facts` ODbL-1.0, optional `BLS 4.0` CC BY 4.0, and deterministic `ua_recipes` computed from CC0 reference ingredients). The exporter refuses any non-redistributable source.
- `--profile local_only`: Personal local imports only (e.g., Silpo / ATB snapshots). Never included in public APK or GitHub Releases.

## Running Tests

```sh
python3 -m pytest tools/fooddb/tests
```
