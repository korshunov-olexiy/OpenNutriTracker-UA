"""Personal retailer supplement. No network, no public export and no in-place updates."""

from __future__ import annotations

import argparse
import csv
import gzip
import json
import math
import re
import shutil
import sqlite3
import tempfile
from collections import Counter, defaultdict
from dataclasses import asdict, dataclass, field
from datetime import date
from pathlib import Path

from fooddb.exporters.sqlite_builder import SqliteCatalogBuilder, verify_sqlite_catalog
from fooddb.models import NutrientValue, ProductRecord, SourceRecord
from fooddb.normalization.barcode import classify_and_validate_barcode
from fooddb.normalization.synonyms import SynonymDictionary
from fooddb.normalization.text import (
    normalize_brand,
    normalize_name,
    normalize_uk_search_text,
)
from fooddb.normalization.units import parse_weight_or_volume
from fooddb.personal import REQUIRED, personal_item
from fooddb.sources.atb import AtbAdapter
from fooddb.sources.silpo import SilpoAdapter
from fooddb.validation import validate_product

SOURCES = {"atb": AtbAdapter.source_info, "silpo": SilpoAdapter.source_info}
SHOP = {"atb": "АТБ", "silpo": "Сільпо"}
HOST = {"atb": "www.atbmarket.com", "silpo": "silpo.ua"}
UNITS = {
    "energy_kcal": "kcal",
    "energy_kj": "kJ",
    "proteins": "g",
    "fat": "g",
    "carbohydrates": "g",
    "saturated_fat": "g",
    "sugars": "g",
    "salt": "g",
    "fiber": "g",
}
SIZE = re.compile(
    r"(?<![\w.,])(?:(\d{1,3})\s*[xх×*]\s*)?(\d+(?:[.,]\d+)?)\s*(мл|л|кг|гр|г|ml|kg|g|l)\b", re.IGNORECASE
)
REJECT = re.compile(
    r"(корм(?:и|у)?\s+(?:для|волог|сух)|для\s+(?:кішок|собак|котів|тварин|котенят|цуценят|птахів|кошенят)|"
    r"(?:^|\s)(?:шампунь|мило|дезодорант|підгузки|серветки|наповнювач|освіжувач|зубна паста)\b|"
    r"зубних щіток|засіб вибіл|ефірна олія|пральн|для миття|для посуду|грн|https?://|Image:|купити в|онлайн-супермаркет)",
    re.IGNORECASE,
)


def clean(text: str | None) -> str:
    # Fix mixed-script OCR/look-alike letters only inside otherwise Cyrillic words.
    def mixed(m):
        word = m[0]
        if not re.search("[а-яґєії]", word, re.IGNORECASE):
            return word
        return word.translate(str.maketrans("aceikmopxtABCEHIKMOPTX", "асеікморхтАВСЕНІКМОРТХ"))

    return re.sub(r"[A-Za-zА-Яа-яҐґЄєІіЇї]+", mixed, normalize_name(text or "").strip())


def measure(name: str) -> tuple[float | None, float | None]:
    if re.search(
        r"(?:\d\s*[-–—]\s*\d|[~≈]\s*\d|\d\s*(?:г|мл)\s*[/×хx*]\s*\d|вагов|на вагу)", name, re.IGNORECASE
    ):
        return None, None
    hits = list(SIZE.finditer(name))
    if len(hits) != 1:
        return None, None
    n, val, unit = hits[0].groups()
    grams, ml = parse_weight_or_volume(val + unit)
    # A 100 g price can be a weighed portion. It is not proof of package size.
    if not n and grams == 100:
        return None, None
    return tuple(round(x * int(n or 1), 3) if x else None for x in (grams, ml))


def canonical(text: str) -> str:
    return normalize_uk_search_text(text).replace("'", "").strip()


def fingerprint(name: str, brand: str | None, grams: float | None, ml: float | None) -> tuple:
    norm = canonical(SIZE.sub(" ", name))
    bn = canonical(brand or "")
    if bn and f" {bn} " not in f" {norm} ":
        norm += " " + bn
    return (" ".join(sorted(norm.split())), grams, ml)


@dataclass
class Listing:
    store: str
    sku: str
    url: str
    name: str
    observed: str
    origin: str
    brand: str | None = None
    category: str | None = None
    basis: str | None = None
    nutrition: dict = field(default_factory=dict)
    gtin: str | None = None
    unavailable: bool = False
    index_age: str | None = None
    issue: str | None = None

    @property
    def key(self) -> str:
        return f"{self.store}-{self.sku}"

    def prepare(self) -> bool:
        self.name = clean(self.name)
        self.brand = normalize_brand(clean(self.brand))
        if self.brand and self.brand.lower() in {
            "без тм",
            "без бренду",
            "без марки",
            "null",
            "undefined",
            "-",
            "без торгової марки",
        }:
            self.brand = None
        if self.brand and re.match(
            r"^(?:##|\[Button:|Країна$|Україна$|Основна інформація|Показати|Торгова марка$)", self.brand
        ):
            self.brand = None
        self.category = clean(self.category) or None
        return bool(
            self.store in HOST
            and re.fullmatch(r"[0-9]{1,16}", self.sku)
            and re.fullmatch("https://" + re.escape(HOST[self.store]) + r"/product/[-a-zA-Z0-9_%]+", self.url)
            and self.name
            and not REJECT.search(self.name)
            and len(self.name.encode("utf-16-le")) <= 600
            and not any(ord(c) < 32 for c in self.name + (self.brand or ""))
            and len((self.brand or "").encode("utf-16-le")) <= 240
            and date.fromisoformat(self.observed)
        )

    def product(self) -> tuple[ProductRecord | None, str]:
        if self.issue:
            return None, self.issue
        if self.basis not in {"per_100g", "per_100ml"} or not all(k in self.nutrition for k in REQUIRED):
            return None, "incomplete"
        n = self.nutrition
        if any(
            k not in UNITS or type(v) not in (float, int) or not math.isfinite(v) or v < 0
            for k, v in n.items()
        ):
            return None, "invalid_value"
        kcal = n["energy_kcal"]
        if "energy_kj" in n and abs(n["energy_kj"] - 4.184 * kcal) > max(7, 0.09 * 4.184 * kcal):
            return None, "energy_units"
        macro = 4 * (n["proteins"] + n["carbohydrates"]) + 9 * n["fat"]
        if abs(kcal - macro) > max(10, kcal * 0.20) or (not kcal and macro > 1):
            return None, "energy_macros"
        if not kcal and not macro and not re.search(r"\b(?:вода|сіль|напій|чай|кава)\b", self.name.lower()):
            return None, "zero_profile"
        grams, ml = measure(self.name)
        bc = classify_and_validate_barcode(self.gtin, source_code=self.store)
        if self.gtin and (
            not bc
            or self.gtin != bc.barcode
            or not self.gtin.isascii()
            or bc.barcode_type == "UPC-E"
            or not int(self.gtin)
        ):
            return None, "invalid_gtin"
        product = ProductRecord(
            slug="private-" + self.key,
            product_kind="packaged",
            name_uk=self.name,
            brand=self.brand,
            net_weight_g=grams,
            net_volume_ml=ml,
            default_basis=self.basis,
            countries_sold=["UKRAINE"],
            barcodes=[bc] if bc else [],
            primary_source_code=self.store,
            trust_rank=6,
            ua_relevance_score=9,
            trust_status="unverified",
            aliases=[(SHOP[self.store], "synonym")],
            source_records=[
                SourceRecord(
                    self.store,
                    self.sku,
                    self.url,
                    self.observed,
                    raw_summary={
                        "origin": self.origin,
                        "index_age": self.index_age,
                        "unavailable_on_page": self.unavailable,
                        "category": self.category,
                    },
                )
            ],
            nutrients={
                (k, self.basis): NutrientValue(k, v, UNITS[k], self.basis, "unverified", self.store)
                for k, v in n.items()
            },
        )
        outcome = validate_product(product)
        if not outcome.valid or outcome.warnings or personal_item(product) is None:
            return None, "validation"
        return product, "accepted"


def order(row: Listing) -> tuple:
    # Stable tie break. An absent stock warning is not a claim about today's stock.
    source = {"product": 0, "category": 1, "index": 2}.get(row.origin, 3)
    age = row.index_age or ""
    recent = {"today": 0, "yesterday": 1, "last week": 7, "last month": 30, "last year": 365}.get(age, 999)
    unit = re.fullmatch(r"(\d+) (day|week|month|year)s? ago", age)
    if unit:
        recent = int(unit[1]) * {"day": 1, "week": 7, "month": 30, "year": 365}[unit[2]]
    return (row.unavailable, source, recent, not row.brand, row.key)


def load_listings(files: list[Path]) -> tuple[list[Listing], Counter]:
    chosen = {}
    stats = Counter()
    for path in files:
        with path.open(encoding="utf-8") as stream:
            for line in stream:
                if not line.strip():
                    continue
                r = Listing(**json.loads(line))
                if not r.prepare():
                    stats["discarded"] += 1
                    continue
                old = chosen.get(r.key)
                if old:
                    stats["repeat_sku"] += 1

                    # Never splice nutrition between records, even for identical titles.
                    def priority(x):
                        return (
                            x.origin == "product",
                            not x.issue and all(k in x.nutrition for k in REQUIRED),
                            x.observed,
                            x.origin == "category",
                            not x.unavailable,
                            bool(x.brand),
                        )

                    if priority(r) <= priority(old):
                        continue
                chosen[r.key] = r
    return sorted(chosen.values(), key=order), stats


def select(rows: list[Listing], base: sqlite3.Connection):
    public_codes = {
        r[0].zfill(14) for r in base.execute("SELECT barcode FROM product_barcodes WHERE checksum_valid=1")
    }
    public_names = set()
    public_titles = set()
    for name, brand, g, ml in base.execute(
        "SELECT display_name_uk,brand_name,net_weight_g,net_volume_ml FROM product_summary_v WHERE product_kind='packaged'"
    ):
        if name:
            public_titles.add(canonical(name))
        if name and brand and (g or ml):
            public_names.add(fingerprint(name, brand, g, ml))
    decisions, groups, products = {}, defaultdict(list), {}
    for r in rows:
        product, why = r.product()
        if product is None:
            decisions[r.key] = why
            continue
        fp = fingerprint(r.name, r.brand, product.net_weight_g, product.net_volume_ml)
        if r.gtin and r.gtin.zfill(14) in public_codes:
            decisions[r.key] = "public_gtin"
        elif not r.gtin and (fp in public_names or canonical(r.name) in public_titles):
            decisions[r.key] = "possible_public_match"
        else:
            # Keep different GTINs distinct. Never assign a barcode using the name.
            key = ("code", r.gtin.zfill(14)) if r.gtin else ("text", canonical(r.name))
            groups[key].append((r, product))
    for group in groups.values():
        values = {(r.basis, *(r.nutrition[k] for k in REQUIRED)) for r, _ in group}
        brands = {canonical(r.brand) for r, _ in group if r.brand}
        if len(values) != 1 or (not group[0][0].gtin and len(brands) > 1):
            for r, _ in group:
                decisions[r.key] = "conflicting"
            continue
        first, p = group[0]
        products[first.key] = p
        decisions[first.key] = "accepted"
        for r, extra in group[1:]:
            decisions[r.key] = "duplicate"
            p.source_records.extend(extra.source_records)
    return decisions, products


def app_payload(
    products: list[ProductRecord], limit: int, max_bytes: int, review: list[dict] | None = None
) -> bytes:
    items = []
    for p in products[:limit]:
        item = personal_item(p)
        if not item:
            raise ValueError(p.slug)
        item["key"] = p.slug.removeprefix("private-")
        # Legacy toMealEntity() treats ml as grams when a label declares per 100 g.
        # Keep the package text, but never pass a quantity in the opposite dimension.
        if review is None:
            item.pop("ml" if item["basis"] == "per_100g" else "grams", None)
        items.append({k: v for k, v in item.items() if v is not None})
    payload = {"format": "uafooddb.personal.v1", "products": items}
    if review:
        payload["review"] = review[:50000]
    data = json.dumps(payload, allow_nan=False, ensure_ascii=False, separators=(",", ":")).encode()
    if not items or len(data) > max_bytes:
        raise ValueError(f"Cannot export {len(items)} products / {len(data)} bytes")
    return data


def index_listings(rows, decisions, output: Path):
    with (
        sqlite3.connect(output / "listings.sqlite") as db,
        (output / "listings.csv").open("w", newline="", encoding="utf-8-sig") as f,
    ):
        db.executescript("""
            CREATE TABLE catalog_metadata(key TEXT PRIMARY KEY,value TEXT NOT NULL);
            INSERT INTO catalog_metadata VALUES ('distribution_scope','local_only');
            CREATE TABLE listings(id INTEGER PRIMARY KEY, store TEXT, sku TEXT, name TEXT, brand TEXT,
                category TEXT, status TEXT, url TEXT, observed TEXT, origin TEXT, index_age TEXT,
                unavailable INTEGER, basis TEXT, gtin TEXT, nutrition_json TEXT, UNIQUE(store,sku));
            CREATE INDEX listings_state ON listings(store,status);
            CREATE VIRTUAL TABLE listings_fts USING fts5(name,brand,category,store,tokenize='unicode61 remove_diacritics 0');
        """)
        writer = csv.writer(f, delimiter=";")
        writer.writerow(
            [
                "Мережа",
                "Код магазину",
                "Назва",
                "Бренд",
                "Категорія",
                "Статус",
                "Сторінка",
                "Дата збору",
                "Джерело",
                "Вік в індексі",
                "Вказано відсутність",
                "База",
                "GTIN",
                "ккал",
                "Білки, г",
                "Жири, г",
                "Вуглеводи, г",
            ]
        )
        for row in rows:
            values = (
                row.store,
                row.sku,
                row.name,
                row.brand,
                row.category,
                decisions[row.key],
                row.url,
                row.observed,
                row.origin,
                row.index_age,
                int(row.unavailable),
                row.basis,
                row.gtin,
            )
            cur = db.execute(
                "INSERT INTO listings VALUES(NULL,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (*values, json.dumps(row.nutrition, allow_nan=False)),
            )
            db.execute(
                "INSERT INTO listings_fts(rowid,name,brand,category,store) VALUES(?,?,?,?,?)",
                (
                    cur.lastrowid,
                    canonical(row.name),
                    canonical(row.brand or ""),
                    canonical(row.category or ""),
                    SHOP[row.store] + " " + row.store,
                ),
            )
            fields = (*values, *(row.nutrition.get(k) for k in REQUIRED))
            writer.writerow(
                [
                    "'" + v if isinstance(v, str) and v.lstrip().startswith(("=", "+", "-", "@")) else v
                    for v in fields
                ]
            )
        db.execute("INSERT INTO listings_fts(listings_fts) VALUES('integrity-check')")
        db.commit()
        if db.execute("PRAGMA integrity_check").fetchone() != ("ok",):
            raise ValueError("Listing index failed")
    db.close()


def review_candidates(db: sqlite3.Connection, path: Path) -> int:
    """Optional leads only. Never propagate an identifier or nutrient through name similarity."""

    def words(name, brand):
        text = canonical(SIZE.sub(" ", name))
        text = re.sub(
            r"\b(?:уп|упак|бут|пак|пет|пл|ск|банка|флоу|скл|флоупак|флоуп|пач|пласт|ет|п|ж|м|б|в|у|е)\b",
            " ",
            text,
        )
        return set(text.split()) - set(canonical(brand).split())

    targets = defaultdict(list)
    for name, brand, slug, grams, ml in db.execute("""
        SELECT display_name_uk,brand_name,slug,net_weight_g,net_volume_ml
        FROM product_summary_v WHERE brand_name IS NOT NULL AND (net_weight_g IS NOT NULL OR net_volume_ml IS NOT NULL)
        AND slug NOT LIKE 'private-atb-%' AND energy_kcal IS NOT NULL AND proteins_g IS NOT NULL
        AND fat_g IS NOT NULL AND carbohydrates_g IS NOT NULL ORDER BY slug
    """):
        if name and brand:
            targets[canonical(brand), grams, ml].append((name, slug, words(name, brand)))
    matches = []
    for sku, name, brand, url in db.execute("""
        SELECT sku,name,brand,url FROM retail_listings WHERE store='atb'
        AND brand IS NOT NULL AND status='incomplete' ORDER BY sku
    """):
        grams, ml = measure(name)
        terms = words(name, brand)
        if not (grams or ml) or not terms:
            continue
        possible = []
        for candidate, slug, other in targets.get((canonical(brand), grams, ml), []):
            if any(any(ch.isdigit() for ch in token) for token in terms ^ other):
                continue
            score = len(terms & other) / len(terms | other)
            if score >= 0.8:
                possible.append((score, candidate, slug))
        if len(possible) == 1:
            score, title, slug = possible[0]
            matches.append((round(score, 3), sku, name, brand, grams, ml, title, slug, url))
    with path.open("w", newline="", encoding="utf-8-sig") as file:
        writer = csv.writer(file, delimiter=";")
        writer.writerow(
            [
                "Подібність слів",
                "Код АТБ",
                "Назва в АТБ",
                "Бренд",
                "г",
                "мл",
                "Можливий відповідник для перевірки",
                "Ідентифікатор відповідника",
                "Посилання АТБ",
            ]
        )
        for row in sorted(matches, key=lambda m: (-m[0], m[1])):
            writer.writerow(
                [
                    "'" + s if isinstance(s, str) and s.lstrip().startswith(("=", "+", "-", "@")) else s
                    for s in row
                ]
            )
    return len(matches)


def build(base: Path, files: list[Path], destination: Path) -> dict:
    if "local_only" not in destination.resolve().parts:
        raise ValueError("Select a destination under local_only/")
    if destination.exists():
        raise FileExistsError("Choose a fresh output directory")
    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=destination.parent) as td:
        temp = Path(td)
        out = temp / "result"
        out.mkdir()
        if base.suffix == ".gz":
            with gzip.open(base, "rb") as z, (temp / "base.db").open("wb") as f:
                shutil.copyfileobj(z, f)
            base = temp / "base.db"
        public = verify_sqlite_catalog(base, expected_profile="public")
        rows, inputs = load_listings(files)
        db = sqlite3.connect(base.resolve().as_uri() + "?mode=ro", uri=True)
        try:
            decisions, products = select(rows, db)
        finally:
            db.close()
        if not products:
            raise ValueError("No complete new products")
        # Retain the full audit trail independently of the app's limit.
        with (out / "listings.jsonl").open("w", encoding="utf-8") as stream:
            for r in rows:
                stream.write(json.dumps(asdict(r), ensure_ascii=False, allow_nan=False) + "\n")
        index_listings(rows, decisions, out)
        items = list(products.values())
        if len(items) > 50000:
            print("Full SQLite retained. App file limited to 50000 complete rows.")
        reasons = Counter(decisions.values())
        synonyms = Path(__file__).resolve().parents[2] / "config" / "ua_synonyms.json"
        builder = SqliteCatalogBuilder(synonyms=SynonymDictionary.from_json_file(synonyms))
        stats = builder.build(
            items,
            SOURCES,
            out,
            profile="local_only",
            private_base=base,
            private_listings=out / "listings.sqlite",
            catalog_version=date.today().strftime("%Y.%m.%d") + "-personal",
            rejected_count=len(rows) - len(items) - reasons["duplicate"],
            merged_duplicates=reasons["duplicate"],
            conflicts=reasons["conflicting"],
        )
        check = verify_sqlite_catalog(stats.db_path, expected_profile="local_only")
        if (
            check["product_count"] != public["product_count"] + len(items)
            or check["fts_count"] != check["product_count"]
        ):
            raise ValueError("Unexpected product/index count")
        db = sqlite3.connect(stats.db_path)
        try:
            if db.execute("PRAGMA foreign_key_check").fetchone():
                raise ValueError("Broken reference")
            db.execute("INSERT INTO products_fts(products_fts) VALUES('integrity-check')")
            db.rollback()
            suggestions = review_candidates(db, out / "atb_candidates.csv")
        finally:
            db.close()
        review = [
            {"key": r.key, "name": r.name, "brand": r.brand}
            for r in rows
            if decisions[r.key] not in {"accepted", "duplicate", "public_gtin"}
        ]
        for label, count, mb in (("compat", 5000, 4), ("full", 50000, 24)):
            (out / f"{label}.personal.json").write_bytes(
                app_payload(items, count, mb * 1024**2, review if label == "full" else None)
            )
        report = {
            "input": dict(inputs),
            "base": public,
            "extended": check,
            "listings": len(rows),
            "candidate_pairs": suggestions,
            "unique_names": len({canonical(r.name) for r in rows}),
            "per_store": {s: dict(Counter(decisions[r.key] for r in rows if r.store == s)) for s in SHOP},
            "status": dict(reasons),
            "accepted": len(items),
            "with_gtin": sum(bool(p.barcodes) for p in items),
            "compat": min(len(items), 5000),
            "full": min(len(items), 50000),
            "review": min(len(review), 50000),
            "review_by_store": dict(Counter(r["key"].split("-")[0] for r in review[:50000])),
            "compat_by_store": dict(Counter(p.primary_source_code for p in items[:5000])),
            "accepted_unavailable": sum(r.unavailable for r in rows if r.key in products),
        }
        report["by_store"] = dict(Counter(r.store for r in rows))
        report["by_origin"] = dict(Counter(f"{r.store}/{r.origin}" for r in rows))
        report["basis"] = dict(Counter(p.default_basis for p in items))
        report["index_age"] = dict(Counter(r.index_age or "direct" for r in rows if r.key in products))
        (out / "report.json").write_text(
            json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
        )
        out.rename(destination)
        return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("listings", nargs="+", type=Path)
    parser.add_argument("--base", type=Path, default=Path("assets/fooddb/uafooddb.sqlite.gz"))
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(build(args.base, args.listings, args.output), indent=2, ensure_ascii=False))
