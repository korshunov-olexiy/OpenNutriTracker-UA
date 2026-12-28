"""Build a private, offline UAFoodDB supplement from retailer HTML snapshots."""
from __future__ import annotations

import argparse
import json
import re
from collections import Counter
from pathlib import Path

from fooddb.cli import build_adapter_registry
from fooddb.models import ProductRecord
from fooddb.normalization.barcode import compute_gtin_check_digit
from fooddb.normalization.text import slugify
from fooddb.sources.store_snapshots import SITES, fetch_snapshots
from fooddb.validation import validate_product

STORES = ("roshen", "milkalliance", "silpo", "atb", "fora", "auchan", "varus")
REQUIRED = ("energy_kcal", "proteins", "fat", "carbohydrates")
OPTIONAL = ("sugars", "saturated_fat", "salt")


def personal_item(product: ProductRecord) -> dict | None:
    if product.primary_source_code not in STORES or not product.name_uk:
        return None
    result = validate_product(product)
    if not result.valid or result.warnings:
        return None
    values = {k: v.value for (k, basis), v in product.nutrients.items()
              if basis == product.default_basis and k in REQUIRED + OPTIONAL and v.value is not None}
    if not all(k in values for k in REQUIRED):
        return None
    if (len(product.name_uk) > 300 or len(product.brand or "") > 120
            or any(values[k] > 100 for k in ("fat", "proteins", "carbohydrates"))
            or values.get("salt", 0) > 100
            or max(product.net_volume_ml or 0, product.net_weight_g or 0) > 100000):
        return None
    codes = {b.barcode for b in product.barcodes if b.checksum_valid and b.barcode_type != "INTERNAL"}
    if len(codes) > 1:
        return None
    code = next(iter(codes), None)
    if code and (not re.fullmatch(r"[0-9]{8}|[0-9]{12,14}", code)
                 or compute_gtin_check_digit(code[:-1]) != int(code[-1]) or int(code) == 0):
        return None
    return {
        "key": slugify(product.slug), "store": product.primary_source_code,
        "name": product.name_uk, "brand": product.brand, "barcode": code,
        "basis": product.default_basis, "grams": product.net_weight_g,
        "ml": product.net_volume_ml, **values,
    }


def export_personal(data_dir: Path, stores: list[str], output: Path) -> Counter:
    if not output.name.endswith(".personal.json"):
        raise ValueError("Use a *.personal.json file outside the public catalog")
    registry = build_adapter_registry()
    stats = Counter()
    items = []
    keys = set()
    barcodes = set()
    for store in stores:
        adapter = registry[store]
        if store not in STORES or adapter.source_info.distribution_scope != "local_only":
            raise ValueError("Only private store snapshots are accepted")
        for path in sorted((data_dir / "local_only" / store).glob("*.html")):
            stats["snapshots"] += 1
            try:
                product = next(adapter.parse([path]), None)
                item = personal_item(product) if product else None
            except (TypeError, ValueError, AttributeError, KeyError):
                item = None
            if not item:
                stats["rejected"] += 1
                continue
            code = (item["barcode"] or "").zfill(14)
            if item["key"] in keys or (item["barcode"] and code in barcodes):
                stats["duplicates"] += 1
                continue
            keys.add(item["key"])
            barcodes.add(code)
            items.append(item)
            stats[store] += 1
    payload = json.dumps({"format": "uafooddb.personal.v1", "products": items},
                         ensure_ascii=False, allow_nan=False).encode()
    if not items or len(items) > 5000 or len(payload) > 4 * 1024 * 1024:
        raise ValueError(f"Expected 1–5000 products and at most 4 MiB, got {len(items)} products")
    output.parent.mkdir(parents=True, exist_ok=True)
    tmp = output.with_suffix(".json.tmp")
    tmp.write_bytes(payload)
    tmp.replace(output)
    stats["exported"] = len(items)
    return stats


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", type=Path, required=True)
    parser.add_argument("--store", action="append", choices=STORES)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--fetch", action="store_true", help="Fetch new ROSHEN and Milk Alliance pages")
    parser.add_argument("--limit", type=int, default=20, help="Maximum new pages per site")
    args = parser.parse_args()
    stores = args.store or list(STORES)
    if args.fetch:
        if args.limit < 1:
            parser.error("--limit must be positive")
        for store in stores:
            if store in SITES:
                print(store, fetch_snapshots(store, args.data_dir, args.limit))
    print(json.dumps(export_personal(args.data_dir, stores, args.output)))
