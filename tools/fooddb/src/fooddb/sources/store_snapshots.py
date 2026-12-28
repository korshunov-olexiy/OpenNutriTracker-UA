"""Opt-in collection of local food pages from two allowlisted public sitemaps."""
from __future__ import annotations

import re
import time
from pathlib import Path
from urllib.robotparser import RobotFileParser
from xml.etree import ElementTree

import requests

SITES = {
    "roshen": ("roshenstores.com", r"/catalog/[a-z0-9-]+/(p[0-9]+)"),
    "milkalliance": (
        "milkalliance.com.ua",
        r"/((?:jogurt|kefir|moloko|smetana|maslo|sir|vershki|riazhanka|ryazhanka|zakvaska|sirok|desert|pasta)-[a-z0-9-]+)/",
    ),
}
AGENT = "OpenNutriTrackerUA-FoodDB/0.1 (+https://github.com/korshunov-olexiy/OpenNutriTracker-UA)"


def fetch_snapshots(store: str, data_dir: Path, limit: int) -> int:
    """Cache up to limit new HTML pages. Stop on denials, never follow redirects."""
    host, pattern = SITES[store]
    base = "https://" + host
    folder = data_dir / "local_only" / store
    folder.mkdir(parents=True, exist_ok=True)
    count = 0
    with requests.Session() as session:
        session.headers.update({"User-Agent": AGENT})
        robots = RobotFileParser()
        response = session.get(base + "/robots.txt", timeout=25, allow_redirects=False)
        if response.status_code != 200:
            raise ValueError(f"{store}: robots.txt HTTP {response.status_code}")
        robots.parse(response.content.decode("utf-8").splitlines())

        def read(url: str) -> bytes:
            if not robots.can_fetch(AGENT, url):
                return b""
            time.sleep(max(2, robots.crawl_delay(AGENT) or 0))
            page = session.get(url, timeout=25, allow_redirects=False)
            if page.status_code == 404 or page.is_redirect:
                return b""
            page.raise_for_status()
            return page.content

        sitemap = ElementTree.fromstring(read(base + "/sitemap.xml"))
        for loc in sitemap.findall("{*}url/{*}loc"):
            match = re.fullmatch(r"https?://" + re.escape(host) + pattern, loc.text or "")
            if not match:
                continue
            target = folder / (match[1] + ".html")
            if target.exists():
                continue
            page = read(re.sub("^http:", "https:", match[0]))
            if page:
                tmp = target.with_suffix(".tmp")
                tmp.write_bytes(page)
                tmp.replace(target)
                count += 1
                if count >= limit:
                    break
    return count
