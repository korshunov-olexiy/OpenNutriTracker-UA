"""Opt-in collection of public listings. Also accepts HTML snapshots with no network."""

from __future__ import annotations

import argparse
import gzip
import json
import re
import sqlite3
import time
import xml.etree.ElementTree as ET
from dataclasses import asdict
from datetime import date
from io import BytesIO
from pathlib import Path
from urllib.parse import urljoin, urlsplit
from urllib.robotparser import RobotFileParser

import requests
from bs4 import BeautifulSoup, SoupStrainer

from fooddb.retail import HOST, UNITS, Listing, clean
from fooddb.sources.atb import extract_nutrition_from_uk_text
from fooddb.sources.silpo import SILPO_SITEMAP_INDEX, parse_silpo_html

ATB = "https://www.atbmarket.com"
ROOTS = [
    "287-ovochi-ta-frukti",
    "285-bakaliya",
    "molocni-produkti-ta-ajca",
    "292-alkogol-i-tyutyun",
    "294-napoi-bezalkogol-ni",
    "maso",
    "siri",
    "299-konditers-ki-virobi",
    "353-riba-i-moreprodukti",
    "325-khlibobulochni-virobi",
    "322-zamorozheni-produkti",
    "kava-caj",
    "cipsi-sneki",
    "360-kovbasa-i-m-yasni-delikatesi",
    "339-dityache-kharchuvannya",
    "415-yapons-ka-kukhnya",
    "502-kulinariya",
]
FOOD_MAP = re.compile(
    r"moloch|fruk|ovoch|m.?ias|ryb|syr|khlib|bakali|kovbas|zdorov|napo|solod|zamo"
    r"|sous|vlasni|lavka|hotovi|gotovi|snek|kav|chai|kondyt|vypich|kulin|kharch"
    r"|morozy|morepro|krup|horikh|yaits|konserv|makaron|soki|soky|voda|vody"
    r"|svi[zj]|gastr|hastr|diet|roslyn|product[-_]?\d",
    re.IGNORECASE,
)
NONFOOD_MAP = re.compile(
    r"tvaryn|tovary-dlia|pobut|kosmet|khimi|hihiien|ihrash|odyag|odiah|petfood|tovar-|zoo|pets-|тютюн|tiutiun",
    re.IGNORECASE,
)
MAX = 24 * 1024**2
AGENT = "OpenNutriTrackerUA-FoodDB/0.1 (+https://github.com/korshunov-olexiy/OpenNutriTracker-UA)"


def safe(store: str, url: str) -> bool:
    p = urlsplit(url)
    if p.scheme != "https" or p.netloc != HOST[store] or p.fragment or ".." in p.path:
        return False
    if p.path == "/robots.txt":
        return not p.query
    if store == "atb" and p.path.removeprefix("/catalog/") in ROOTS and p.path.startswith("/catalog/"):
        return not p.query or bool(re.fullmatch(r"page=[1-9]\d{0,2}", p.query))
    if p.query:
        return False
    if store == "silpo" and re.fullmatch(r"/[a-zA-Z0-9_./-]+\.xml(?:\.gz)?", p.path):
        return True
    return bool(re.fullmatch(r"/product/[-a-zA-Z0-9_]+", p.path))


def atb_category(html: str, url: str) -> tuple[list[Listing], list[str]]:
    """Only use links and explicit identifiers. A cart's default weight is not net mass."""
    soup = BeautifulSoup(html, "html.parser", parse_only=SoupStrainer(["article", "a"]))
    rows = []
    for block in soup.find_all("article"):
        data = block.select_one("[data-productid]")
        a = next((a for a in block.select('a[href^="/product/"]') if a.get_text(strip=True)), None)
        if not data or not a:
            continue
        target = urljoin(ATB, a["href"])
        if safe("atb", target):
            rows.append(
                Listing(
                    "atb",
                    data["data-productid"],
                    target,
                    a.get_text(" ", strip=True),
                    date.today().isoformat(),
                    "category",
                    data.get("data-brand"),
                    data.get("data-category"),
                )
            )
    base = url.split("?")[0]
    pages = {urljoin(url, a["href"]) for a in soup.select('a[href*="page="]')}
    return rows, sorted(x for x in pages if x.startswith(base + "?") and safe("atb", x))


def atb_details(html: str, url: str = "") -> Listing | None:
    soup = BeautifulSoup(html, "html.parser")
    title = soup.find("h1")
    link = soup.select_one('link[rel="canonical"]')
    if link:
        url = urljoin(ATB, link["href"]).rstrip("/")
    if not title or not safe("atb", url):
        return None
    data = soup.select_one("[data-productid]") or {}
    ld = {}
    for script in soup.select('script[type="application/ld+json"]'):
        try:
            obj = json.loads(script.string or "")
        except ValueError:
            continue
        if isinstance(obj, dict) and obj.get("@type") == "Product":
            ld = obj
            break
    sku = str(ld.get("sku") or data.get("data-productid") or "")
    if not sku or (ld.get("sku") and data.get("data-productid") and sku != data["data-productid"]):
        return None
    name = clean(title.get_text(" ", strip=True))
    brand = data.get("data-brand")
    if not brand and isinstance(ld.get("brand"), dict):
        brand = ld["brand"].get("name")
    row = Listing(
        "atb", sku, url, name, date.today().isoformat(), "product", brand, data.get("data-category")
    )
    row.gtin = next((str(ld[k]) for k in ("gtin13", "gtin14", "gtin12", "gtin8", "gtin") if ld.get(k)), None)
    row.unavailable = "Немає в наявності" in soup.get_text(" ", strip=True)
    # Never parse HTML comments, recommendations, or an entire page as nutrition.
    blocks = soup.select(".product-characteristics, .product-about, .product-description")
    chunks = [
        clean(b.get_text(" ", strip=True))
        for b in blocks
        if not any(parent in blocks for parent in b.parents)
    ]
    if not any(re.search("ккал|kcal", t, re.IGNORECASE) for t in chunks):
        chunks.append(clean(ld.get("description") or ""))
    text = " ".join(dict.fromkeys(chunks)).lower()
    units = set(re.findall(r"(?<!\d)100\s*(г|мл|ml|g)\b", text))
    bases = {"per_100ml" if u in ("мл", "ml") else "per_100g" for u in units}
    if len(bases) == 1:
        row.basis = bases.pop()
    if re.match(r"^(сет|асорті|набір)\b", name.lower()) or len(re.findall(r"\d\s*(?:ккал|kcal)", text)) > 1:
        row.issue = "multiple_panels"
        return row
    if not re.search(r"\d\s*(?:ккал|kcal)", text):
        return row
    if not re.search(r"(?:цінність|калорійність).{0,65}100\s*(?:г|мл|ml|g)\b", text):
        row.issue = "missing_basis"
        return row
    if re.search(r"(?:білки|жири|вуглеводи)\s*[:–—-]?\s*(?:не (?:більше|менше)|[<>~≈])", text):
        row.issue = "inequality"
        return row
    n = extract_nutrition_from_uk_text(text)
    if not re.search(r"\d\s*(?:кдж|kj)", text):
        n.pop("energy_kj", None)
    for pattern, main, sub in [
        (r"жири,\s*з них насичені", "fat", "saturated_fat"),
        (r"вуглеводи,\s*з них цукри", "carbohydrates", "sugars"),
    ]:
        m = re.search(pattern + r"\s*(\d+(?:[.,]\d+)?)\s*г\s*(?:\(g\))?\s*,\s*(\d+(?:[.,]\d+)?)\s*г", text)
        if m:
            n[main], n[sub] = [float(s.replace(",", ".")) for s in m.groups()]
    row.nutrition = {k: v for k, v in n.items() if k in UNITS}
    return row


def silpo_details(html: str, url: str = "") -> Listing | None:
    soup = BeautifulSoup(html, "html.parser", parse_only=SoupStrainer(["link", "script", "h1"]))
    link = soup.select_one('link[rel="canonical"]')
    if link:
        url = urljoin("https://silpo.ua", link["href"]).rstrip("/")
    ident = re.search(r"-(\d+)$", url)
    if not ident or not safe("silpo", url):
        return None
    p = parse_silpo_html(str(soup), url)
    if not p:
        return None
    name = clean(soup.h1.get_text(" ", strip=True) if soup.h1 else p.name_uk)
    row = Listing("silpo", ident.group(1), url, name, date.today().isoformat(), "product", p.brand)
    if p.categories:
        row.category = p.categories[0][1]
    if len(p.barcodes) == 1:
        row.gtin = p.barcodes[0].barcode
    script = soup.find("script", id="xProduct")
    if not script:
        return row
    xp = json.loads(script.string or "{}")
    groups = [g for g in xp.get("attributeGroups", []) if str(g.get("key")).lower() == "nutrient"]
    if len(groups) != 1:
        row.issue = "multiple_panels" if groups else "incomplete"
        return row
    group = groups[0]
    unit = re.search(r"\b100\s*(г|мл)\b", str(group.get("tag")).lower())
    if not unit:
        row.issue = "missing_basis"
        return row
    row.basis = "per_100g" if unit[1] == "г" else "per_100ml"
    keys = {
        "proteins": "proteins",
        "protein": "proteins",
        "fat": "fat",
        "fats": "fat",
        "carbohydrates": "carbohydrates",
        "carbs": "carbohydrates",
    }
    for attr in group.get("attributes", []):
        key = str((attr.get("attribute") or {}).get("key")).lower()
        value = str((attr.get("value") or {}).get("title")).strip().replace(",", ".")
        if key in keys and re.fullmatch(r"\d+(?:\.\d+)?", value):
            row.nutrition[keys[key]] = float(value)
        if key == "calorie" and re.fullmatch(r"\d+(?:\.\d+)?(?:\s*/\s*(?:\d+(?:\.\d+)?)?)?", value):
            kcal, _, kj = value.partition("/")
            row.nutrition["energy_kcal"] = float(kcal)
            if kj.strip():
                row.nutrition["energy_kj"] = float(kj)
    return row


def sitemap(body: bytes):
    if body[:2] == b"\x1f\x8b":
        with gzip.GzipFile(fileobj=BytesIO(body)) as stream:
            body = stream.read(MAX + 1)
    if len(body) > MAX or b"<!DOCTYPE" in body.upper():
        raise ValueError("Unsupported sitemap")
    root = ET.fromstring(body)
    if root.tag.split("}")[-1] not in ("sitemapindex", "urlset"):
        raise ValueError("Not a sitemap")
    for el in root:
        loc = el.find("{*}loc")
        url = (loc.text or "").strip().rstrip("/") if loc is not None else ""
        if not safe("silpo", url):
            continue
        if "/product/" in url:
            if not NONFOOD_MAP.search(url):
                yield url, "product"
        elif not NONFOOD_MAP.search(url) and FOOD_MAP.search(url):
            yield url, "map"


class StopSite(RuntimeError):
    pass


class Reader:
    def __init__(self, store: str, delay: float):
        self.store, self.delay, self.last = store, max(2.0, delay), 0.0
        self.session = requests.Session()
        self.session.headers["User-Agent"] = AGENT
        self.rules = RobotFileParser()
        body = self.get("https://" + HOST[store] + "/robots.txt", robot=True)
        if not body or b"user-agent" not in body.lower():
            raise StopSite("Invalid robots.txt")
        self.rules.parse(body.decode("utf-8-sig").splitlines())
        self.delay = max(self.delay, self.rules.crawl_delay(AGENT) or 0)

    def get(self, url: str, *, robot: bool = False) -> bytes:
        if not safe(self.store, url) or (not robot and not self.rules.can_fetch(AGENT, url)):
            raise StopSite("Blocked by origin policy or robots.txt")
        time.sleep(max(0, self.delay - (time.monotonic() - self.last)))
        self.last = time.monotonic()
        with self.session.get(url, allow_redirects=False, stream=True, timeout=(12, 40)) as resp:
            if resp.status_code in (404, 410):
                return b""
            if resp.status_code != 200 or resp.headers.get("cf-mitigated"):
                raise StopSite(f"HTTP {resp.status_code}, stopped without retries")
            body = bytearray()
            for piece in resp.iter_content(65536):
                body.extend(piece)
                if len(body) > MAX:
                    raise StopSite("Response too large")
            if any(s in body[:6000].lower() for s in (b"just a moment...", b"cf-chl-", b"captcha challenge")):
                raise StopSite("Challenge")
            return bytes(body)


def collect(work: Path, store: str, limit: int, delay: float, fetch: bool, seed: Path | None = None):
    if "local_only" not in work.resolve().parts:
        raise ValueError("Use local_only/ for private files")
    work.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(work / (store + ".db"))
    db.executescript("""
        CREATE TABLE IF NOT EXISTS queue(url TEXT PRIMARY KEY, kind TEXT, done INTEGER DEFAULT 0);
        CREATE INDEX IF NOT EXISTS queue_next ON queue(done,kind);
        CREATE TABLE IF NOT EXISTS facts(sku TEXT PRIMARY KEY, data TEXT, detail INTEGER);
    """)

    def save(r):
        if r and r.prepare():
            db.execute(
                """INSERT INTO facts VALUES(?,?,?) ON CONFLICT(sku) DO UPDATE SET
                       data=excluded.data, detail=excluded.detail WHERE excluded.detail>=facts.detail""",
                (r.sku, json.dumps(asdict(r), ensure_ascii=False), int(r.origin == "product")),
            )

    parse = atb_details if store == "atb" else silpo_details
    blocked = False
    try:
        if seed:
            with seed.open(encoding="utf-8") as stream, db:
                for line in stream:
                    if not line.strip():
                        continue
                    row = Listing(**json.loads(line))
                    if (
                        row.store == store
                        and row.prepare()
                        and safe(store, row.url)
                        and row.origin != "product"
                        and row.product()[0] is None
                    ):
                        db.execute("INSERT OR IGNORE INTO queue(url,kind) VALUES(?,'product')", (row.url,))
        for file in sorted((work / store).glob("*.html")):
            if file.stat().st_size > MAX:
                continue
            row = parse(file.read_text(encoding="utf-8"))
            with db:
                save(row)
                if row:
                    db.execute("INSERT OR REPLACE INTO queue VALUES(?,'product',1)", (row.url,))
        if fetch:
            seeds = (
                [(ATB + "/catalog/" + k, "category") for k in ROOTS]
                if store == "atb"
                else [(SILPO_SITEMAP_INDEX, "map")]
            )
            with db:
                db.executemany("INSERT OR IGNORE INTO queue(url,kind) VALUES(?,?)", seeds)
            reader = Reader(store, delay)
            for i in range(limit):
                next_item = db.execute(
                    "SELECT url,kind FROM queue WHERE done=0 ORDER BY kind,rowid LIMIT 1"
                ).fetchone()
                if not next_item:
                    break
                url, kind = next_item
                body = reader.get(url)
                with db:
                    if body and kind == "map":
                        nodes = list(sitemap(body))
                        if not nodes:
                            raise StopSite("No eligible sitemap links")
                        db.executemany("INSERT OR IGNORE INTO queue(url,kind) VALUES(?,?)", nodes)
                    elif body and kind == "category":
                        rows, links = atb_category(body.decode("utf-8"), url)
                        if not rows:
                            raise StopSite("Unexpected category page")
                        db.executemany(
                            "INSERT OR IGNORE INTO queue(url,kind) VALUES(?,'category')",
                            [(x,) for x in links],
                        )
                        for row in rows:
                            save(row)
                            db.execute(
                                "INSERT OR IGNORE INTO queue(url,kind) VALUES(?,'product')", (row.url,)
                            )
                    elif body:
                        row = parse(body.decode("utf-8"), url)
                        if row and row.url != url:
                            raise StopSite("Product canonical URL mismatch")
                        save(row)
                        if not row:
                            print("No readable product", url)
                    db.execute("UPDATE queue SET done=? WHERE url=?", (1 if body else 2, url))
                if not i % 25:
                    print(store, i + 1, "pages in this run", flush=True)
    except (
        requests.RequestException,
        StopSite,
        ET.ParseError,
        ValueError,
        AttributeError,
        TypeError,
        KeyError,
    ) as e:
        print(store, str(e))
        blocked = True
    finally:
        target = work / (store + ".jsonl")
        tmp = target.with_suffix(".tmp")
        with tmp.open("w", encoding="utf-8") as out:
            for (row,) in db.execute("SELECT data FROM facts ORDER BY sku"):
                out.write(row + "\n")
        tmp.replace(target)
        print(
            store,
            db.execute("SELECT COUNT(*) FROM facts").fetchone()[0],
            "listings,",
            db.execute("SELECT COUNT(*) FROM queue WHERE done=0").fetchone()[0],
            "pending",
        )
        db.close()
    return not blocked


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--work", type=Path, required=True)
    parser.add_argument("--store", choices=tuple(HOST), required=True)
    parser.add_argument("--fetch", action="store_true")
    parser.add_argument(
        "--seed", type=Path, help="Enqueue missing product pages from a previous listings.jsonl"
    )
    parser.add_argument("--limit", type=int, default=100)
    parser.add_argument("--delay", type=float, default=2.5)
    args = parser.parse_args()
    if args.limit < 1:
        parser.error("Positive limit required")
    if not collect(args.work, args.store, args.limit, args.delay, args.fetch, args.seed):
        raise SystemExit(2)
