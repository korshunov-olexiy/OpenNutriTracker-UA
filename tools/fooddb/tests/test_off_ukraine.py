import json
from pathlib import Path

from fooddb.cli import CONFIG_DIR, build_adapter_registry
from fooddb.sources.openfoodfacts import OpenFoodFactsAdapter
from fooddb.validation import validate_product


def test_ukraine_supplement_has_complete_distinct_products() -> None:
    adapter = OpenFoodFactsAdapter()
    codes = set()
    for line in (CONFIG_DIR / "off_ukraine.jsonl").read_text(encoding="utf-8").splitlines():
        raw = json.loads(line)
        product = adapter.parse_record(raw)
        assert product and product.name_uk and "UKRAINE" in product.countries_sold
        assert product.barcodes and product.barcodes[0].checksum_valid
        code = product.barcodes[0].barcode.zfill(14)
        assert code not in codes
        codes.add(code)
        assert product.source_records[0].external_id == raw["code"]
        assert raw["last_modified_t"] > 0
        for key in ("energy_kcal", "proteins", "fat", "carbohydrates"):
            assert product.nutrients[key, product.default_basis].value is not None
        result = validate_product(product)
        assert result.valid and not result.warnings, (code, result)
    assert len(codes) >= 239


def test_supplement_only_fills_missing_gtins_and_names(tmp_path: Path) -> None:
    base = {
        "code": "4823077614675",
        "countries_tags": ["en:ukraine"],
        "product_name": "Cookies",
        "completeness": 1,
        "nutriments": {"energy-kcal_100g": 450},
    }
    bulk = tmp_path / "bulk.jsonl"
    bulk.write_text(json.dumps(base), encoding="utf-8")
    saved = {
        **base,
        "code": "0" + base["code"],
        "product_name_uk": "Печиво",
        "nutriments": {"energy-kcal_100g": 453, "fat_100g": 17.3},
        "allergens_tags": ["en:milk"],
    }
    extra = {**saved, "code": "3083680090742", "product_name_uk": "Квасоля"}
    (tmp_path / "off_ukraine.jsonl").write_text(
        json.dumps(saved) + "\n" + json.dumps(extra), encoding="utf-8"
    )
    adapter = build_adapter_registry(tmp_path)["openfoodfacts"]
    current, added = adapter.parse([bulk])
    assert current.name_uk == "Печиво"
    assert current.trust_status == "unverified"
    assert current.nutrients["energy_kcal", "per_100g"].data_status == "unverified"
    assert current.nutrients["energy_kcal", "per_100g"].value == 450
    assert ("fat", "per_100g") not in current.nutrients
    assert not current.allergens_contains
    assert added.name_uk == "Квасоля"
    assert len(list(adapter.parse([bulk], limit=1))) == 1
