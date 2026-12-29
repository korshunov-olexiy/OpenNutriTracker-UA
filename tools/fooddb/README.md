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

## Ukrainian packaged products

`config/off_ukraine.jsonl` contains 239 additional products from
[Open Food Facts contributors](https://world.openfoodfacts.org/data)
([ODbL 1.0](https://opendatacommons.org/licenses/odbl/1-0/), contents DbCL 1.0).
The 2026-12-28 snapshot uses the [OFF search API](https://search.openfoodfacts.org/docs)
with `q=countries:"en:ukraine"` and `langs=uk`. Ukrainian names were cleaned or
translated and multipack quantities normalized. Each GTIN links back to
`https://world.openfoodfacts.org/product/{code}` via `source_records`.
The country tag indicates reported sales, without guaranteeing current stock.

A normal unlimited OFF build reads the supplement alongside the bulk export.
On matching GTINs the bulk record wins and only a missing Ukrainian name is
filled. Limited test imports skip the supplement. To run the ETL on the
supplement alone, copy it into an empty data directory under `off/` and build
with `--source openfoodfacts --data-dir <directory>` without `--fetch`.

## Running Tests

```sh
python3 -m pytest tools/fooddb/tests
```

## Персональний каталог магазинів

Для АТБ та «Сільпо» дивіться [повну інструкцію](../../docs/RETAIL_LOCAL.md).
Команда fooddb.retail зберігає індекс усіх назв і створює окремий файл для старого
імпортера та розширений файл для версії з локальним індексом SQLite + FTS5.
Наведена нижче команда fooddb.personal зберігає старі обмеження експорту.

У корені проєкту виконайте команду в середовищі Python з залежностями ETL.

```sh
PYTHONPATH=tools/fooddb/src python -m fooddb.personal --data-dir build/private \
  --fetch --limit 20 --output build/private/stores.personal.json
```

Параметр `--fetch` додає до кешу до 20 нових сторінок кожного доступного
джерела (ROSHEN та «Молочний альянс»). Без нього команда працює офлайн.
Для інших мереж збережіть сторінки товарів у форматі HTML в
`build/private/local_only/<store>/`. Підтримуються `atb`, `silpo`, `fora`,
`auchan`, `varus`. Потрібні дані про харчову цінність у самому HTML.
Сторінки лише з JavaScript або без повних КБЖВ пропускаються. Для повторного
завантаження конкретного товару перемістіть його HTML за межі кешу.

В Android відкрийте налаштування UAFoodDB, натисніть «Імпортувати файл» і
виберіть `stores.personal.json`. Після підтвердження файл замінить попередній
персональний каталог для всіх профілів пристрою. Вибирайте повний файл з усіма
потрібними магазинами. Ліміт експорту fooddb.personal становить 5000 товарів і 4 МіБ. Товари без GTIN
доступні за назвою. Збіги з основною базою за GTIN пропускаються.
«Видалити каталог» прибирає імпортовану копію зі сховища застосунку.
Завантажений файл, кеш HTML і записи щоденника залишаються на місці.

Формат `uafooddb.personal.v1` містить масив `products`. Кожен запис містить
`key` із префіксом магазину, `store`, `name`, `basis` (`per_100g` або `per_100ml`),
`energy_kcal`, `proteins`, `fat`, `carbohydrates`. Необов’язкові поля включають
`barcode` (рядок), `brand`, `grams`, `ml`, `sugars`, `saturated_fat`, `salt`.
Нутрієнти вказано у грамах. Файли та сторінки магазинів призначені тільки для
особистого використання. Не додавайте їх до Git, APK або артефактів CI.
