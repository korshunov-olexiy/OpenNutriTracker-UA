import json

from fooddb.normalization.barcode import compute_gtin_check_digit
from fooddb.sources.atb import extract_nutrition_from_uk_text, parse_atb_html
from fooddb.sources.openfoodfacts import OpenFoodFactsAdapter, is_ukrainian_market_product
from fooddb.sources.silpo import parse_silpo_html


def test_off_parser_and_482_secondary_signal_rule() -> None:
    ean = "482002470001" + str(compute_gtin_check_digit("482002470001"))
    # Only 482 prefix with no Ukraine country/lang/brand must NOT be blindly treated as UA proof
    only_482 = {"code": ean, "product_name": "Some Export Candy", "countries_tags": ["en:germany"]}
    is_ua, _score = is_ukrainian_market_product(only_482)
    assert is_ua is False

    # Parquet list-of-dicts record sold in Ukraine
    doc = {
        "code": ean,
        "product_name": [{"lang": "uk", "text": "Молоко ультрапастеризоване Яготинське 2,6%"}],
        "brands": "Яготинське",
        "countries_tags": ["en:ukraine"],
        "quantity": "900 г",
        "ingredients_text": [{"lang": "uk", "text": "Молоко коров'яче незбиране, молоко знежирене"}],
        "allergens_tags": ["en:milk"],
        "additives_tags": ["en:e330"],
        "nutriments": [
            {"name": "energy-kcal", "100g": 53},
            {"name": "proteins", "100g": 2.8},
            {"name": "fat", "100g": 2.6},
            {"name": "carbohydrates", "100g": 4.7},
            {"name": "calcium", "100g": 0.12},  # OFF stores minerals in g -> 120 mg
        ],
        "completeness": 0.85,
    }
    adapter = OpenFoodFactsAdapter()
    rec = adapter.parse_record(doc)
    assert rec is not None
    assert rec.name_uk == "Молоко ультрапастеризоване Яготинське 2,6%"
    assert rec.brand == "Яготинське"
    assert rec.fat_percent == 2.6
    assert rec.net_weight_g == 900.0
    assert rec.barcodes[0].barcode == ean
    assert rec.nutrients[("calcium", "per_100g")].value == 120.0
    assert "milk" in rec.allergens_contains
    assert "E330" in rec.additives


def test_silpo_html_parser_extracts_xproduct_and_keeps_mpn_out_of_gtin() -> None:
    xproduct = {
        "id": "1ed0769f-test",
        "title": "Масло солодковершкове «Яготинське» екстра 82,5%",
        "sectionSlug": "maslo-4980",
        "attributeGroups": [
            {
                "key": "composition",
                "tag": "Склад",
                "attributes": [{"value": {"title": "Вершки пастеризовані з коров'ячого молока"}}],
            },
            {
                "key": "generalInfo",
                "tag": "Загальна інформація",
                "attributes": [
                    {"attribute": {"key": "country"}, "value": {"title": "Україна"}},
                    {"attribute": {"key": "brand"}, "value": {"title": "Яготинське"}},
                ],
            },
            {
                "key": "nutrient",
                "tag": "Харчова цінність на 100 г",
                "attributes": [
                    {"attribute": {"key": "calorie"}, "value": {"title": "748/3075"}},
                    {"attribute": {"key": "proteins"}, "value": {"title": 0.5}},
                    {"attribute": {"key": "fats"}, "value": {"title": 82.5}},
                    {"attribute": {"key": "carbohydrates"}, "value": {"title": 0.8}},
                ],
            },
        ],
    }
    ld = {
        "@context": "https://schema.org/",
        "@type": "Product",
        "name": "Масло солодковершкове «Яготинське» екстра 82,5% 180г",
        "mpn": "874616",
    }
    html = (
        f'<html><body><script id="xProduct" type="application/json">{json.dumps(xproduct)}</script>'
        f'<script type="application/ld+json">{json.dumps(ld)}</script></body></html>'
    )
    rec = parse_silpo_html(html, source_url="https://silpo.ua/product/test-874616")
    assert rec is not None
    assert rec.brand == "Яготинське"
    assert rec.country_of_origin == "Україна"
    assert rec.net_weight_g == 180.0
    assert rec.fat_percent == 82.5
    assert rec.nutrients[("energy_kcal", "per_100g")].value == 748.0
    assert rec.nutrients[("energy_kj", "per_100g")].value == 3075.0
    assert rec.nutrients[("fat", "per_100g")].value == 82.5
    assert rec.barcodes == []  # MPN 874616 MUST NOT become a GTIN
    assert "milk" in rec.allergens_contains


def test_atb_embedded_composition_nutrition_parser() -> None:
    text = (
        "Склад: молоко коров'яче знежирене, закваска. "
        "Поживна цінність на 100 г продукту: білки — 16,5 г, жири — 5,0 г "
        "(з них насичені жирні кислоти 3,2 г), вуглеводи — 1,8 г (цукри 1,5 г), сіль 0,1 г. "
        "Енергетична цінність: 118 ккал / 494 кДж."
    )
    parsed = extract_nutrition_from_uk_text(text)
    assert parsed["proteins"] == 16.5
    assert parsed["fat"] == 5.0
    assert parsed["saturated_fat"] == 3.2
    assert parsed["carbohydrates"] == 1.8
    assert parsed["sugars"] == 1.5
    assert parsed["salt"] == 0.1
    assert parsed["energy_kcal"] == 118.0
    assert parsed["energy_kj"] == 494.0

    html = f"""
    <html><body>
      <h1>Сир кисломолочний Своя Лінія 5% 350г</h1>
      <div class="product-characteristics">{text}</div>
    </body></html>
    """
    rec = parse_atb_html(html)
    assert rec is not None
    assert rec.net_weight_g == 350.0
    assert rec.fat_percent == 5.0
    assert rec.nutrients[("proteins", "per_100g")].value == 16.5
    assert rec.ingredients_text_uk is not None and "молоко" in rec.ingredients_text_uk.lower()
