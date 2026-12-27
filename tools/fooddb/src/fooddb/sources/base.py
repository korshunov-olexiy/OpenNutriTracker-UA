from __future__ import annotations

import hashlib
import json
import logging
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

import requests

from fooddb.models import LicenseInfo, ProductRecord, SourceInfo
from fooddb.validation.security import validate_https_url

logger = logging.getLogger(__name__)


LICENSES: dict[str, LicenseInfo] = {
    "CC0-1.0": LicenseInfo(
        code="CC0-1.0",
        name="Creative Commons Zero v1.0 Universal",
        spdx_id="CC0-1.0",
        url="https://creativecommons.org/publicdomain/zero/1.0/",
        redistribution_allowed=True,
        attribution_text="U.S. Department of Agriculture, Agricultural Research Service — FoodData Central (CC0 1.0).",
    ),
    "ODbL-1.0": LicenseInfo(
        code="ODbL-1.0",
        name="Open Database License 1.0",
        spdx_id="ODbL-1.0",
        url="https://opendatacommons.org/licenses/odbl/1-0/",
        redistribution_allowed=True,
        attribution_text="Open Food Facts contributors (https://world.openfoodfacts.org/), ODbL 1.0 / DbCL 1.0.",
    ),
    "CC-BY-4.0": LicenseInfo(
        code="CC-BY-4.0",
        name="Creative Commons Attribution 4.0 International",
        spdx_id="CC-BY-4.0",
        url="https://creativecommons.org/licenses/by/4.0/",
        redistribution_allowed=True,
        attribution_text="Max Rubner-Institut (2025): Bundeslebensmittelschlüssel (BLS), Version 4.0. DOI: 10.25826/Data20251217-134202-0 (CC BY 4.0).",
    ),
    "GPL-3.0": LicenseInfo(
        code="GPL-3.0",
        name="GNU General Public License v3.0",
        spdx_id="GPL-3.0-or-later",
        url="https://www.gnu.org/licenses/gpl-3.0.html",
        redistribution_allowed=True,
        attribution_text="OpenNutriTracker UA curated Ukrainian dishes calculated deterministically from CC0/CC-BY reference ingredients.",
    ),
    "PROPRIETARY_NO_REDISTRIBUTION": LicenseInfo(
        code="PROPRIETARY_NO_REDISTRIBUTION",
        name="Proprietary Website Content (Local Personal Use Only)",
        spdx_id=None,
        url=None,
        redistribution_allowed=False,
        attribution_text="Local personal import only. Redistribution in public APK or GitHub Releases is prohibited without explicit permission.",
    ),
}


@dataclass
class PoliteHttpConfig:
    user_agent: str = "OpenNutriTrackerUA-FoodDB/0.1 (+https://github.com/simonoppowa/OpenNutriTracker)"
    rate_limit_sec: float = 1.5
    timeout_sec: float = 30.0
    max_retries: int = 3
    backoff_base_sec: float = 2.0
    cache_dir: Path | None = None
    error_log_path: Path | None = None


class PoliteHttpClient:
    """Rate-limited HTTP client with conditional requests, backoff, caching, and error logging.
    Never bypasses CAPTCHA, Cloudflare challenges, WAF blocks, or auth gates."""

    def __init__(self, config: PoliteHttpConfig) -> None:
        self.config = config
        self._last_request_at = 0.0
        self._session = requests.Session()
        self._session.headers.update({"User-Agent": config.user_agent})
        if config.cache_dir:
            config.cache_dir.mkdir(parents=True, exist_ok=True)

    def _log_error(self, url: str, reason: str) -> None:
        logger.warning("HTTP error for %s: %s", url, reason)
        if self.config.error_log_path:
            self.config.error_log_path.parent.mkdir(parents=True, exist_ok=True)
            entry = {
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "url": url,
                "reason": reason,
            }
            with open(self.config.error_log_path, "a", encoding="utf-8") as fh:
                fh.write(json.dumps(entry, ensure_ascii=False) + "\n")

    def _wait_rate_limit(self) -> None:
        elapsed = time.monotonic() - self._last_request_at
        if elapsed < self.config.rate_limit_sec:
            time.sleep(self.config.rate_limit_sec - elapsed)
        self._last_request_at = time.monotonic()

    def _cache_paths(self, url: str) -> tuple[Path, Path] | None:
        if not self.config.cache_dir:
            return None
        key = hashlib.sha256(url.encode("utf-8")).hexdigest()
        return (
            self.config.cache_dir / f"{key}.body",
            self.config.cache_dir / f"{key}.meta.json",
        )

    def get_bytes(self, url: str, *, use_cache: bool = True) -> tuple[int, bytes, dict[str, str]]:
        safe_url = validate_https_url(url)
        cache_pair = self._cache_paths(safe_url) if use_cache else None
        headers: dict[str, str] = {}
        cached_body: bytes | None = None
        cached_meta: dict[str, Any] = {}

        if cache_pair and cache_pair[0].exists() and cache_pair[1].exists():
            cached_meta = json.loads(cache_pair[1].read_text(encoding="utf-8"))
            cached_body = cache_pair[0].read_bytes()
            if cached_meta.get("etag"):
                headers["If-None-Match"] = cached_meta["etag"]
            if cached_meta.get("last_modified"):
                headers["If-Modified-Since"] = cached_meta["last_modified"]

        for attempt in range(self.config.max_retries + 1):
            self._wait_rate_limit()
            try:
                resp = self._session.get(
                    safe_url,
                    headers=headers,
                    timeout=self.config.timeout_sec,
                    allow_redirects=True,
                )
            except requests.RequestException as exc:
                self._log_error(safe_url, f"request_exception:{exc}")
                if attempt < self.config.max_retries:
                    time.sleep(self.config.backoff_base_sec * (2**attempt))
                    continue
                raise

            # Never bypass anti-bot challenges or access denials
            if resp.status_code in (401, 403):
                cf_mitigated = resp.headers.get("cf-mitigated", "")
                reason = f"blocked_http_{resp.status_code}"
                if cf_mitigated:
                    reason += f"_cf_{cf_mitigated}"
                self._log_error(safe_url, reason)
                return resp.status_code, b"", dict(resp.headers)

            if resp.status_code == 304 and cached_body is not None:
                return 200, cached_body, cached_meta.get("headers", {})

            if resp.status_code in (429, 500, 502, 503, 504):
                self._log_error(safe_url, f"retryable_http_{resp.status_code}")
                if attempt < self.config.max_retries:
                    retry_after = resp.headers.get("Retry-After")
                    wait = (
                        min(float(retry_after), 60.0)
                        if retry_after and retry_after.isdigit()
                        else self.config.backoff_base_sec * (2**attempt)
                    )
                    time.sleep(wait)
                    continue
                return resp.status_code, resp.content, dict(resp.headers)

            if resp.status_code == 200 and cache_pair:
                cache_pair[0].write_bytes(resp.content)
                cache_pair[1].write_text(
                    json.dumps(
                        {
                            "url": safe_url,
                            "fetched_at": datetime.now(timezone.utc).isoformat(),
                            "etag": resp.headers.get("ETag"),
                            "last_modified": resp.headers.get("Last-Modified"),
                            "headers": dict(resp.headers),
                        },
                        ensure_ascii=False,
                        indent=2,
                    ),
                    encoding="utf-8",
                )
            return resp.status_code, resp.content, dict(resp.headers)

        return 0, b"", {}

    def download_file(self, url: str, dest: Path, *, chunk_size: int = 1 << 18) -> Path:
        safe_url = validate_https_url(url)
        dest.parent.mkdir(parents=True, exist_ok=True)
        tmp = dest.with_suffix(dest.suffix + ".part")
        self._wait_rate_limit()
        with self._session.get(safe_url, stream=True, timeout=180) as resp:
            resp.raise_for_status()
            with open(tmp, "wb") as fh:
                for chunk in resp.iter_content(chunk_size=chunk_size):
                    if chunk:
                        fh.write(chunk)
        tmp.replace(dest)
        return dest


@dataclass
class CheckpointStore:
    path: Path
    processed_ids: set[str] = field(default_factory=set)

    def load(self) -> None:
        if self.path.exists():
            data = json.loads(self.path.read_text(encoding="utf-8"))
            self.processed_ids = set(data.get("processed_ids", []))

    def mark(self, item_id: str) -> None:
        self.processed_ids.add(item_id)

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(
            json.dumps(
                {
                    "updated_at": datetime.now(timezone.utc).isoformat(),
                    "count": len(self.processed_ids),
                    "processed_ids": sorted(self.processed_ids),
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )


class BaseSourceAdapter(ABC):
    """Universal interface for every UAFoodDB data source (open or local_only)."""

    source_info: SourceInfo
    enabled_by_default: bool = True
    blocked_reason: str | None = None

    @abstractmethod
    def discover(self, data_dir: Path, limit: int | None = None) -> list[str]:
        """Discover source identifiers/files/URLs to ingest."""

    @abstractmethod
    def fetch(self, data_dir: Path, *, limit: int | None = None, resume: bool = True) -> list[Path]:
        """Fetch raw source data into data_dir."""

    @abstractmethod
    def parse(self, raw_paths: list[Path], *, limit: int | None = None) -> Iterator[ProductRecord]:
        """Stream normalized ProductRecord objects from raw files."""

    def license_info(self) -> LicenseInfo:
        return LICENSES[self.source_info.license_code]

    def allowed_for_profile(self, profile: str) -> bool:
        if self.blocked_reason:
            return False
        if profile == "public":
            return (
                self.source_info.distribution_scope == "public"
                and self.license_info().redistribution_allowed
            )
        return profile == "local_only"
