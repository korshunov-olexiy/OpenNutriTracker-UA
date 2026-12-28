import sqlite3
from pathlib import Path

from fooddb.exporters import (
    SqliteCatalogBuilder,
    generate_quality_report,
    run_catalog_benchmark,
    verify_sqlite_catalog,
)
from fooddb.exporters.benchmark import search_catalog_fts5
from fooddb.models import BarcodeRecord, NutrientValue, ProductRecord, SourceInfo, SourceRecord, TrustStatus
from fooddb.normalization.barcode import compute_gtin_check_digit
from fooddb.normalization.synonyms import SynonymDictionary

CONFIG_DIR = Path(__file__).resolve().parent.parent / "config"


def _sample_products() -> tuple[list[ProductRecord], dict[str, SourceInfo]]:
    sources = {
        "openfoodfacts": SourceInfo("openfoodfacts", "Open Food Facts", "https://world.openfoodfacts.org/", "ODbL-1.0", "public", 3),
        "usda_sr_legacy": SourceInfo("usda_sr_legacy", "USDA SR Legacy", "https://fdc.nal.usda.gov/", "CC0-1.0", "public", 5),
        "ua_recipes": SourceInfo("ua_recipes", "UA Recipes", None, "GPL-3.0", "public", 5),
    }
    ean_milk = "482002470001" + str(compute_gtin_check_digit("482002470001"))
    ean_oil = "482000131001" + str(compute_gtin_check_digit("482000131001"))

    def nv(code: str, val: float, unit: str, src: str) -> NutrientValue:
        return NutrientValue(code, val, unit, "per_100g", TrustStatus.REFERENCE.value, src, "2026-12-27", 3)

    prods = [
        ProductRecord(
            slug="milk-yahotynske-2-6",
            product_kind="packaged",
            name_uk="Молоко ультрапастеризоване Яготинське 2,6%",
            brand="Яготинське",
            fat_percent=2.6,
            ua_relevance_score=12.0,
            primary_source_code="openfoodfacts",
            barcodes=[BarcodeRecord(ean_milk, "EAN-13", True, True, "openfoodfacts")],
            nutrients={
                ("energy_kcal", "per_100g"): nv("energy_kcal", 53, "kcal", "openfoodfacts"),
                ("proteins", "per_100g"): nv("proteins", 2.8, "g", "openfoodfacts"),
                ("fat", "per_100g"): nv("fat", 2.6, "g", "openfoodfacts"),
                ("carbohydrates", "per_100g"): nv("carbohydrates", 4.7, "g", "openfoodfacts"),
            },
            ingredients_text_uk="Молоко коров'яче",
            source_records=[SourceRecord("openfoodfacts", ean_milk, fetched_at="2026-12-27")],
        ),
        ProductRecord(
            slug="oil-oleina",
            product_kind="packaged",
            name_uk="Олія соняшникова рафінована Олейна",
            brand="Олейна",
            ua_relevance_score=11.0,
            primary_source_code="openfoodfacts",
            barcodes=[BarcodeRecord(ean_oil, "EAN-13", True, True, "openfoodfacts")],
            nutrients={
                ("energy_kcal", "per_100g"): nv("energy_kcal", 899, "kcal", "openfoodfacts"),
                ("proteins", "per_100g"): nv("proteins", 0.0, "g", "openfoodfacts"),
                ("fat", "per_100g"): nv("fat", 99.9, "g", "openfoodfacts"),
                ("carbohydrates", "per_100g"): nv("carbohydrates", 0.0, "g", "openfoodfacts"),
            },
            source_records=[SourceRecord("openfoodfacts", ean_oil, fetched_at="2026-12-27")],
        ),
        ProductRecord(
            slug="cottage-cheese-5",
            product_kind="basic",
            name_uk="Сир кисломолочний 5%",
            primary_source_code="usda_sr_legacy",
            ua_relevance_score=10.0,
            nutrients={("energy_kcal", "per_100g"): nv("energy_kcal", 121, "kcal", "usda_sr_legacy")},
            source_records=[SourceRecord("usda_sr_legacy", "173417", fetched_at="2026-12-27")],
        ),
        ProductRecord(
            slug="buckwheat-cooked",
            product_kind="basic",
            name_uk="Гречка варена (гречана каша)",
            primary_source_code="usda_sr_legacy",
            ua_relevance_score=10.0,
            nutrients={("energy_kcal", "per_100g"): nv("energy_kcal", 92, "kcal", "usda_sr_legacy")},
            source_records=[SourceRecord("usda_sr_legacy", "170287", fetched_at="2026-12-27")],
        ),
        ProductRecord(
            slug="chicken-breast-raw",
            product_kind="basic",
            name_uk="Куряче філе (сире)",
            primary_source_code="usda_sr_legacy",
            ua_relevance_score=10.0,
            nutrients={("energy_kcal", "per_100g"): nv("energy_kcal", 120, "kcal", "usda_sr_legacy")},
            source_records=[SourceRecord("usda_sr_legacy", "171077", fetched_at="2026-12-27")],
        ),
        ProductRecord(
            slug="beet-boiled",
            product_kind="basic",
            name_uk="Буряк варений",
            primary_source_code="usda_sr_legacy",
            ua_relevance_score=10.0,
            nutrients={("energy_kcal", "per_100g"): nv("energy_kcal", 44, "kcal", "usda_sr_legacy")},
            source_records=[SourceRecord("usda_sr_legacy", "169146", fetched_at="2026-12-27")],
        ),
        ProductRecord(
            slug="pork-loin-raw",
            product_kind="basic",
            name_uk="Свинина (пісне м'ясо, сира)",
            primary_source_code="usda_sr_legacy",
            ua_relevance_score=10.0,
            nutrients={("energy_kcal", "per_100g"): nv("energy_kcal", 143, "kcal", "usda_sr_legacy")},
            source_records=[SourceRecord("usda_sr_legacy", "168249", fetched_at="2026-12-27")],
        ),
        ProductRecord(
            slug="ua-dish-borshch",
            product_kind="recipe",
            name_uk="Борщ український класичний",
            primary_source_code="ua_recipes",
            ua_relevance_score=12.0,
            nutrients={("energy_kcal", "per_100g"): nv("energy_kcal", 58, "kcal", "ua_recipes")},
            source_records=[SourceRecord("ua_recipes", "ua-dish-borshch", fetched_at="2026-12-27")],
        ),
        ProductRecord(
            slug="ua-dish-varenyky",
            product_kind="recipe",
            name_uk="Вареники з картоплею",
            primary_source_code="ua_recipes",
            ua_relevance_score=12.0,
            nutrients={("energy_kcal", "per_100g"): nv("energy_kcal", 165, "kcal", "ua_recipes")},
            source_records=[SourceRecord("ua_recipes", "ua-dish-varenyky", fetched_at="2026-12-27")],
        ),
    ]
    return prods, sources


def test_sqlite_fts5_all_14_ukrainian_control_queries(tmp_path: Path) -> None:
    prods, sources = _sample_products()
    builder = SqliteCatalogBuilder(
        synonyms=SynonymDictionary.from_json_file(CONFIG_DIR / "ua_synonyms.json"),
        allergens_path=CONFIG_DIR / "allergens_efsa.json",
        additives_path=CONFIG_DIR / "additives_efsa.json",
        weighted_rules_path=CONFIG_DIR / "weighted_barcodes.json",
    )
    stats = builder.build(prods, sources, tmp_path, profile="public", catalog_version="test-1")
    ver = verify_sqlite_catalog(stats.db_path, expected_profile="public")
    assert ver["integrity_check"] == "ok"
    assert ver["product_count"] == len(prods)

    conn = sqlite3.connect(f"file:{stats.db_path}?mode=ro", uri=True)
    try:
        control_queries = [
            "молоко яготин",
            "яготинське 2.6",
            "яготинське 2,6%",
            "творог",
            "сир кисломолочний",
            "гречка",
            "гречана каша",
            "куряче філе",
            "буряк варений",
            "олія олейна",
            "м'ясо",
            "м’ясо",
            "борщ",
            "вареники",
        ]
        for q in control_queries:
            hits = search_catalog_fts5(conn, q, limit=5)
            assert len(hits) >= 1, f"Control query returned 0 results: {q!r}"

        # Direct barcode lookup
        ean = prods[0].barcodes[0].barcode
        bc_hits = search_catalog_fts5(conn, ean, limit=5)
        assert bc_hits and bc_hits[0]["slug"] == "milk-yahotynske-2-6"
    finally:
        conn.close()

    # Quality report + benchmark
    json_p, md_p, report = generate_quality_report(stats.db_path, tmp_path, gz_path=stats.gz_path)
    assert json_p.exists() and md_p.exists()
    assert report["total_products"] == len(prods)
    assert report["unique_valid_barcodes"] == 2
    bench = run_catalog_benchmark(stats.db_path)
    assert bench["barcode_p95_ms"] < 100.0
    assert bench["text_p95_ms"] < 200.0


def test_brand_outranks_ingredient_match(tmp_path: Path) -> None:
    products, sources = _sample_products()
    milk, oil = products[:2]
    milk.brand = "Промінь"
    oil.ingredients_text_uk = "Промінь"
    milk.ua_relevance_score = oil.ua_relevance_score
    stats = SqliteCatalogBuilder().build([milk, oil], sources, tmp_path, compress=False)
    with sqlite3.connect(stats.db_path) as conn:
        results = search_catalog_fts5(conn, "промінь")
    assert [item["slug"] for item in results] == [milk.slug, oil.slug]
