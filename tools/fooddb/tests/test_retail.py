import gzip
import hashlib
import json
import sqlite3
from dataclasses import asdict, replace
from pathlib import Path

import pytest
from fooddb.exporters.sqlite_builder import (
    LicensingViolationError,
    SqliteCatalogBuilder,
    verify_sqlite_catalog,
)
from fooddb.retail import Listing, app_payload, build, load_listings, measure, select
from fooddb.retail_collect import (
    ATB,
    Reader,
    StopSite,
    atb_category,
    atb_details,
    collect,
    safe,
    silpo_details,
    sitemap,
)

SAMPLE = Listing(
    "silpo",
    "902",
    "https://silpo.ua/product/syr-902",
    "Сир «Зразок» 250г",
    "2026-12-29",
    "index",
    "Зразок",
    basis="per_100g",
    nutrition={"energy_kcal": 118, "energy_kj": 494, "proteins": 16.5, "fat": 5, "carbohydrates": 1.8},
)
BASE = Path(__file__).resolve().parents[3] / "assets/fooddb/uafooddb.sqlite.gz"


def test_card_names_and_masses():
    assert measure("Напій 0,95 л") == (None, 950)
    assert measure("Сир, 4*90г/уп") == (360, None)
    assert measure("Огірок, 100г") == (None, None)
    assert measure("Сирок 80-95 г") == (None, None)
    assert measure("Сир 0.45кг") == (450, None)
    assert not replace(SAMPLE, name="Корм для котів").prepare()
    assert not replace(SAMPLE, url="https://example.org/product/x").prepare()


def test_compat_never_substitutes_volume_for_mass():
    product, _ = replace(SAMPLE, name="Кефір 950 мл").product()
    assert product.net_volume_ml == 950
    item = json.loads(app_payload([product], 5000, 4 * 1024**2))["products"][0]
    assert "ml" not in item and "grams" not in item and item["basis"] == "per_100g"
    assert "950" in item["name"]


def test_atb_visible_facts_only():
    html = """<h1>Сир 250 г</h1><span data-productid='123' data-brand='Тест'></span>
    <script type='application/ld+json'>{"@type":"Product","name":"Купити за 100 грн","sku":"123"}</script>
    <div class='product-characteristics'><!-- На 100 г енергія 450 ккал, жири 6 г. -->
    Поживна цінність на 100 г. 118 ккал, білки 16,5 г, жири 5 г, вуглеводи 1,8 г.</div>"""
    url = ATB + "/product/syr"
    item = atb_details(html, url)
    assert item.name == "Сир 250 г" and item.gtin is None
    assert item.product()[0].nutrients[("energy_kcal", "per_100g")].value == 118
    assert atb_details(html.replace("на 100 г", "на порцію"), url).product()[0] is None
    assert atb_details(html.replace("118 ккал", "118 ккал або 120 ккал"), url).issue == "multiple_panels"
    listing, links = atb_category(
        """
    <article><a href='/product/a'>Хліб</a><div data-productid='314' data-category='Хліб'></div></article>
    <a href='/catalog/285-bakaliya?page=4'>4</a><a href='https://example.org/?page=6'>6</a>
    """,
        ATB + "/catalog/285-bakaliya",
    )
    assert len(listing) == 1 and listing[0].sku == "314" and listing[0].gtin is None
    assert links == [ATB + "/catalog/285-bakaliya?page=4"]


def test_silpo_liquid_basis_and_no_use_of_mpn():
    props = {
        "title": "Кефір",
        "externalProductId": "4820024700016",
        "attributeGroups": [
            {
                "key": "nutrient",
                "tag": "Харчова цінність на 100 мл",
                "attributes": [
                    {"attribute": {"key": k}, "value": {"title": v}}
                    for k, v in [
                        ("calorie", "53/222"),
                        ("proteins", "2,9"),
                        ("fats", 2.5),
                        ("carbohydrates", 4.7),
                    ]
                ],
            }
        ],
    }
    html = f'<script id="xProduct">{json.dumps(props, ensure_ascii=False)}</script><h1>Кефір 1л</h1>'
    r = silpo_details(html, "https://silpo.ua/product/kefir-99")
    p, _ = r.product()
    assert p.net_volume_ml == 1000 and p.barcodes == [] and p.default_basis == "per_100ml"
    assert r.sku == "99"
    assert silpo_details(html.replace("100 мл", "порцію"), r.url).product()[0] is None


@pytest.mark.parametrize(
    ("change", "expected"),
    [
        ({"energy_kcal": 555}, "energy_units"),
        ({"proteins": -3}, "invalid_value"),
        ({"carbohydrates": float("nan")}, "invalid_value"),
        ({"sugars": 19}, "validation"),
        ({"energy_kcal": 330, "energy_kj": 1381}, "energy_macros"),
    ],
)
def test_reject_suspect_rows(change, expected):
    r = replace(SAMPLE, nutrition={**SAMPLE.nutrition, **change})
    assert r.product() == (None, expected)


def test_restricted_links_and_gzip():
    assert not safe("silpo", "https://silpo.ua@fake.invalid/product/a-1")
    assert not safe("atb", ATB + "/product/a?sort=asc")
    assert not safe("atb", ATB + "/catalog/285-bakaliya?per-page=200")
    assert not safe("silpo", "https://silpo.ua/cart")
    assert not safe("silpo", "https://silpo.ua/product/../other")
    body = b'<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"><url><loc>https://silpo.ua/product/syr-4</loc></url><url><loc>https://example.org/product/o-4</loc></url></urlset>'
    assert list(sitemap(gzip.compress(body))) == [("https://silpo.ua/product/syr-4", "product")]


def test_resume_and_failure_do_not_skip_next_page(monkeypatch, tmp_path):
    work = tmp_path / "local_only"
    attempts = []

    def response(self, url, **kwargs):
        if url.endswith("robots.txt"):
            return b"User-agent: *\nDisallow: /cart"
        attempts.append(url)
        if url.endswith(".xml"):
            return b"<urlset><url><loc>https://silpo.ua/product/kefir-1</loc></url><url><loc>https://silpo.ua/product/kefir-2</loc></url></urlset>"
        if url.endswith("-2"):
            raise StopSite("HTTP 403")
        return b'<script id="xProduct">{"title":"Kefir"}</script>'

    monkeypatch.setattr(Reader, "get", response)
    assert collect(work, "silpo", 2, 2, True)
    assert not collect(work, "silpo", 2, 2, True)
    assert len(attempts) == 3 and attempts[-1].endswith("-2")
    assert json.loads((work / "silpo.jsonl").read_text())["sku"] == "1"
    assert collect(work, "silpo", 9, 2, False)
    assert len(attempts) == 3


def test_private_build_roundtrip_and_licensing(tmp_path):
    seed = tmp_path / "in.jsonl"
    same = replace(SAMPLE, sku="903", url="https://silpo.ua/product/syr-903")
    pending = replace(
        SAMPLE, store="atb", sku="614", url=ATB + "/product/moloko", name="Молоко", nutrition={}
    )
    duplicate = replace(SAMPLE, sku="905", gtin="4820000195423", url="https://silpo.ua/product/syr-905")
    seed.write_text("".join(json.dumps(asdict(x)) + "\n" for x in [SAMPLE, same, pending, duplicate, SAMPLE]))
    assert load_listings([seed])[1]["repeat_sku"] == 1
    original = hashlib.sha256(BASE.read_bytes()).hexdigest()
    output = tmp_path / "local_only" / "test"
    report = build(BASE, [seed], output)
    assert report["accepted"] == 1 and report["review"] == 1
    assert report["status"]["duplicate"] == 1 and report["status"]["public_gtin"] == 1
    assert hashlib.sha256(BASE.read_bytes()).hexdigest() == original
    db = output / "uafooddb_local.sqlite"
    assert (
        verify_sqlite_catalog(db, expected_profile="local_only")["product_count"]
        == report["base"]["product_count"] + 1
    )
    with pytest.raises(RuntimeError):
        verify_sqlite_catalog(db, expected_profile="public")
    with pytest.raises(LicensingViolationError):
        SqliteCatalogBuilder().build([], {}, tmp_path / "bad", private_base=db)
    with sqlite3.connect(db) as c:
        assert c.execute("select count(*) from retail_fts where retail_fts match 'молоко'").fetchone() == (1,)
        assert c.execute("select count(*) from products where slug='private-atb-614'").fetchone() == (0,)
        assert c.execute(
            "select count(*) from source_records where source_url like 'https://silpo.ua/product/syr-%'"
        ).fetchone() == (2,)
        _, items = select([SAMPLE, replace(same, nutrition={**same.nutrition, "fat": 5.1})], c)
        assert not items
    payload = json.loads((output / "full.personal.json").read_bytes())
    assert payload["review"][0]["key"] == "atb-614"
    assert "review" not in json.loads((output / "compat.personal.json").read_bytes())
    with pytest.raises(FileExistsError):
        build(BASE, [seed], output)
