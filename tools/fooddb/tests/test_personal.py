import json
from pathlib import Path

import pytest

from fooddb.cli import build_adapter_registry
from fooddb.personal import STORES, export_personal


def test_store_import_is_private_and_idempotent(tmp_path: Path) -> None:
    registry = build_adapter_registry()
    assert all(not registry[k].allowed_for_profile("public") for k in STORES)
    store = tmp_path / "local_only" / "roshen"
    store.mkdir(parents=True)
    html = """
        <script type="application/ld+json">
        {"@type":"Product","sku":"123","gtin13":"4823077614675","name":"Печиво 100 г"}
        </script>
        <div class="product-info__composition">На 100 г: 400 ккал;
        жири – 20 г; вуглеводи – 50 г; білки – 5 г; сіль – 0,5 г.</div>
    """
    (store / "a.html").write_text(html, encoding="utf-8")
    (store / "b.html").write_text(html, encoding="utf-8")
    (store / "c.html").write_text(html.replace("На 100 г", "На порцію"), encoding="utf-8")
    output = tmp_path / "test.personal.json"
    stats = export_personal(tmp_path, ["roshen"], output)
    assert stats["duplicates"] == stats["rejected"] == stats["exported"] == 1
    before = output.read_bytes()
    item, = json.loads(before)["products"]
    assert item["salt"] == 0.5 and item["barcode"] == "4823077614675"
    with pytest.raises(ValueError):
        export_personal(tmp_path, ["atb"], output)
    assert output.read_bytes() == before


def test_milk_snapshot_has_explicit_gtin_and_weight(tmp_path: Path) -> None:
    store = tmp_path / "local_only" / "milkalliance"
    store.mkdir(parents=True)
    (store / "milk.html").write_text("""
        <title>Кефір - ТМ «Приклад»</title><h1>Кефір</h1>
        <table>Поживна цінність на 100 г продукту: 49 ккал
        Жири 2,5 г Вуглеводи 3,5 г Білки 3 г</table>
        <table>Маса нетто 500 г Штрих-код 4820024700016</table>
    """, encoding="utf-8")
    output = tmp_path / "milk.personal.json"
    export_personal(tmp_path, ["milkalliance"], output)
    item, = json.loads(output.read_bytes())["products"]
    assert item["brand"] == "Приклад" and item["grams"] == 500
    assert item["fat"] == 2.5 and item["barcode"] == "4820024700016"


def test_fetch_respects_robots_hosts_and_cache(tmp_path: Path, monkeypatch) -> None:
    import requests

    from fooddb.sources import store_snapshots

    calls = []
    pages = {
        "https://roshenstores.com/robots.txt": "User-agent: *\nDisallow: /catalog/private/",
        "https://roshenstores.com/sitemap.xml": """
          <urlset>
            <url><loc>https://example.com/catalog/other/p1</loc></url>
            <url><loc>https://roshenstores.com/catalog/private/p2</loc></url>
            <url><loc>https://roshenstores.com/catalog/check/p3</loc></url>
          </urlset>""",
        "https://roshenstores.com/catalog/check/p3": "<html/>",
    }

    def get(self, url, *, timeout, allow_redirects):
        assert not allow_redirects
        calls.append(url)
        response = requests.Response()
        response.status_code = 200
        response._content = pages[url].encode()
        return response

    monkeypatch.setattr(requests.Session, "get", get)
    monkeypatch.setattr(store_snapshots.time, "sleep", lambda _: None)
    assert store_snapshots.fetch_snapshots("roshen", tmp_path, 1) == 1
    assert store_snapshots.fetch_snapshots("roshen", tmp_path, 1) == 0
    assert calls.count("https://roshenstores.com/catalog/check/p3") == 1
