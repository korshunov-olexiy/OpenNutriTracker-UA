import sqlite3
import zipfile
from pathlib import Path

import pytest

from fooddb.exporters.sqlite_builder import (
    LicensingViolationError,
    SqliteCatalogBuilder,
    verify_sqlite_catalog,
)
from fooddb.models import ProductRecord, SourceInfo
from fooddb.validation.security import (
    SecurityError,
    safe_extract_zip,
    sanitize_fts5_query,
    validate_https_url,
)


def test_public_profile_rejects_proprietary_local_only_source(tmp_path: Path) -> None:
    silpo_src = {
        "silpo": SourceInfo("silpo", "Silpo", "https://silpo.ua/", "PROPRIETARY_NO_REDISTRIBUTION", "local_only", 4)
    }
    prod = ProductRecord(slug="silpo-1", product_kind="packaged", name_uk="Масло", primary_source_code="silpo")
    builder = SqliteCatalogBuilder()

    with pytest.raises(LicensingViolationError):
        builder.build([prod], silpo_src, tmp_path, profile="public")

    # local_only profile permits it explicitly
    stats = builder.build([prod], silpo_src, tmp_path, profile="local_only", compress=False)
    ver = verify_sqlite_catalog(stats.db_path, expected_profile="local_only")
    assert ver["distribution_scope"] == "local_only"


def test_security_url_validation() -> None:
    assert validate_https_url("https://fdc.nal.usda.gov/data.zip").startswith("https://")
    for bad in [
        "file:///etc/passwd",
        "javascript:alert(1)",
        "http://example.com/file.zip",
        "https://127.0.0.1/secret",
        "https://169.254.169.254/latest/meta-data/",
        "https://localhost/admin",
    ]:
        with pytest.raises(SecurityError):
            validate_https_url(bad)


def test_security_zip_path_traversal_and_bomb(tmp_path: Path) -> None:
    evil_zip = tmp_path / "traversal.zip"
    with zipfile.ZipFile(evil_zip, "w") as zf:
        zf.writestr("../../evil.txt", "pwned")
    with pytest.raises(SecurityError):
        safe_extract_zip(evil_zip, tmp_path / "out1")

    bomb_zip = tmp_path / "bomb.zip"
    with zipfile.ZipFile(bomb_zip, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("zeros.txt", "0" * (2 * 1024 * 1024))
    with pytest.raises(SecurityError):
        safe_extract_zip(bomb_zip, tmp_path / "out2", max_total_bytes=1024 * 1024, max_ratio=20.0)


def test_security_corrupt_sqlite_rejected(tmp_path: Path) -> None:
    corrupt = tmp_path / "corrupt.sqlite"
    corrupt.write_bytes(b"not a valid sqlite database payload 1234567890")
    with pytest.raises((sqlite3.DatabaseError, RuntimeError)):
        verify_sqlite_catalog(corrupt)


def test_security_fts5_sql_injection_sanitized() -> None:
    payloads = [
        "'; DROP TABLE products; --",
        'молоко" OR 1=1 --',
        "NEAR(a, b) NOT (c)",
        "*** ^^^ :::",
    ]
    for p in payloads:
        sanitized = sanitize_fts5_query(p)
        assert "DROP TABLE" not in sanitized
        assert ";" not in sanitized
        # Verify safe execution against an in-memory FTS5 table
        conn = sqlite3.connect(":memory:")
        conn.execute("CREATE VIRTUAL TABLE t USING fts5(x)")
        conn.execute("INSERT INTO t(x) VALUES ('молоко яготинське')")
        if sanitized:
            conn.execute("SELECT x FROM t WHERE t MATCH ?", (sanitized,)).fetchall()
        conn.close()
