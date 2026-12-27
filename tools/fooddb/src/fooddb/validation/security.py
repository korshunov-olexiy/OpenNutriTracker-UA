from __future__ import annotations

import ipaddress
import os
import re
import zipfile
from pathlib import Path
from urllib.parse import urlparse

from fooddb.normalization.text import normalize_uk_search_text


class SecurityError(ValueError):
    """Raised when an input violates URL, archive, or query security constraints."""


_FORBIDDEN_SCHEMES = {"file", "ftp", "javascript", "data", "gopher"}
_FTS_TOKEN_RE = re.compile(r"[\w'.]+", re.UNICODE)


def validate_https_url(url: str, allow_http_localhost: bool = False) -> str:
    """Ensure URL uses HTTPS and does not target local/private network addresses."""
    if not url or not isinstance(url, str):
        raise SecurityError("Empty or invalid URL.")
    parsed = urlparse(url.strip())
    scheme = (parsed.scheme or "").lower()
    if scheme in _FORBIDDEN_SCHEMES:
        raise SecurityError(f"Forbidden URL scheme: {scheme}")
    if scheme != "https":
        if not (allow_http_localhost and scheme == "http" and parsed.hostname in ("127.0.0.1", "localhost")):
            raise SecurityError(f"Only HTTPS URLs are permitted, got: {scheme}")
    host = (parsed.hostname or "").strip().lower()
    if not host:
        raise SecurityError("URL missing hostname.")
    if not allow_http_localhost and host in ("localhost", "localhost.localdomain"):
        raise SecurityError("Localhost URLs are not permitted.")
    ip = None
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        ip = None
    if ip is not None and not allow_http_localhost and (
        ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_multicast
    ):
        raise SecurityError(f"Private/reserved IP target blocked: {host}")
    return url.strip()


def safe_extract_zip(
    zip_path: Path,
    dest_dir: Path,
    *,
    max_files: int = 500,
    max_total_bytes: int = 512 * 1024 * 1024,
    max_ratio: float = 100.0,
) -> list[Path]:
    """Safely extract ZIP archive with path-traversal and zip-bomb protections."""
    dest_root = dest_dir.resolve()
    dest_root.mkdir(parents=True, exist_ok=True)
    extracted: list[Path] = []
    total_written = 0

    with zipfile.ZipFile(zip_path, "r") as zf:
        infos = zf.infolist()
        if len(infos) > max_files:
            raise SecurityError(f"Archive exceeds maximum file count ({len(infos)} > {max_files}).")

        for info in infos:
            # Reject symlinks (Unix mode 0120000)
            unix_mode = (info.external_attr >> 16) & 0o170000
            if unix_mode == 0o120000:
                raise SecurityError(f"Archive contains forbidden symlink: {info.filename}")

            # Check path traversal
            member_path = (dest_root / info.filename).resolve()
            if member_path != dest_root and not str(member_path).startswith(str(dest_root) + os.sep):
                raise SecurityError(f"Path traversal detected in archive member: {info.filename}")

            if info.is_dir():
                member_path.mkdir(parents=True, exist_ok=True)
                continue

            # Check declared compression ratio and size
            if info.file_size > max_total_bytes:
                raise SecurityError(f"Archive member exceeds size limit: {info.filename}")
            if info.compress_size > 0 and (info.file_size / info.compress_size) > max_ratio:
                raise SecurityError(
                    f"Suspicious compression ratio (possible zip bomb) in {info.filename}"
                )

            member_path.parent.mkdir(parents=True, exist_ok=True)
            with zf.open(info, "r") as src, open(member_path, "wb") as dst:
                while True:
                    chunk = src.read(65536)
                    if not chunk:
                        break
                    total_written += len(chunk)
                    if total_written > max_total_bytes:
                        dst.close()
                        member_path.unlink(missing_ok=True)
                        raise SecurityError(f"Archive exceeded uncompressed limit ({max_total_bytes} bytes).")
                    dst.write(chunk)
            extracted.append(member_path)

    return extracted


def sanitize_fts5_query(raw_query: str, prefix_last: bool = True) -> str:
    """Convert raw user query into safe double-quoted FTS5 tokens immune to SQL/FTS injection."""
    norm = normalize_uk_search_text(raw_query)
    if not norm:
        return ""
    tokens = [t for t in _FTS_TOKEN_RE.findall(norm) if t and t != "'"]
    if not tokens:
        return ""
    parts: list[str] = []
    for idx, tok in enumerate(tokens[:12]):
        safe_tok = tok.replace('"', "")
        if not safe_tok:
            continue
        if prefix_last and idx == len(tokens[:12]) - 1 and len(safe_tok) >= 2:
            parts.append(f'"{safe_tok}"*')
        else:
            parts.append(f'"{safe_tok}"')
    return " ".join(parts)
