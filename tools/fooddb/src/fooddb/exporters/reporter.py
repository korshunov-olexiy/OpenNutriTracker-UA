from __future__ import annotations

import hashlib
import json
import sqlite3
from pathlib import Path
from typing import Any


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        while chunk := fh.read(1 << 18):
            h.update(chunk)
    return h.hexdigest()


def generate_quality_report(
    db_path: Path,
    output_dir: Path,
    *,
    gz_path: Path | None = None,
    rejected_count: int = 0,
    rejection_reasons: dict[str, int] | None = None,
    merged_duplicates: int | None = None,
    conflicts_count: int | None = None,
) -> tuple[Path, Path, dict[str, Any]]:
    """Generate complete JSON + Markdown quality report covering all metrics from Section 28."""
    conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    try:
        meta = dict(conn.execute("SELECT key, value FROM catalog_metadata").fetchall())

        def scalar(sql: str) -> int:
            return int(conn.execute(sql).fetchone()[0])

        total_products = scalar("SELECT COUNT(*) FROM products WHERE is_active = 1")
        by_kind = dict(
            conn.execute("SELECT product_kind, COUNT(*) FROM products GROUP BY product_kind").fetchall()
        )
        by_source = dict(
            conn.execute(
                """SELECT ps.code, COUNT(DISTINCT sr.product_id)
                   FROM source_records sr
                   JOIN product_sources ps ON ps.id = sr.source_id
                   GROUP BY ps.code
                   ORDER BY COUNT(DISTINCT sr.product_id) DESC"""
            ).fetchall()
        )
        unique_barcodes = scalar(
            "SELECT COUNT(DISTINCT barcode) FROM product_barcodes WHERE checksum_valid = 1"
        )
        products_with_barcode = scalar(
            "SELECT COUNT(DISTINCT product_id) FROM product_barcodes WHERE checksum_valid = 1"
        )
        without_barcode = max(0, total_products - products_with_barcode)
        ukrainian_names = scalar("SELECT COUNT(DISTINCT product_id) FROM product_names WHERE lang = 'uk'")
        with_kcal = scalar(
            "SELECT COUNT(DISTINCT product_id) FROM product_nutrients WHERE nutrient_code = 'energy_kcal' AND value IS NOT NULL"
        )
        with_full_macros = scalar(
            """SELECT COUNT(*) FROM (
                   SELECT product_id FROM product_nutrients
                   WHERE nutrient_code IN ('proteins', 'fat', 'carbohydrates') AND value IS NOT NULL
                   GROUP BY product_id
                   HAVING COUNT(DISTINCT nutrient_code) = 3
               )"""
        )
        with_ingredients = scalar(
            "SELECT COUNT(DISTINCT product_id) FROM product_ingredients WHERE length(trim(ingredients_text)) > 0"
        )
        with_allergens = scalar("SELECT COUNT(DISTINCT product_id) FROM product_allergens")
        with_sugars = scalar(
            "SELECT COUNT(DISTINCT product_id) FROM product_nutrients WHERE nutrient_code = 'sugars' AND value IS NOT NULL"
        )
        with_salt = scalar(
            "SELECT COUNT(DISTINCT product_id) FROM product_nutrients WHERE nutrient_code IN ('salt', 'sodium') AND value IS NOT NULL"
        )
        with_fiber = scalar(
            "SELECT COUNT(DISTINCT product_id) FROM product_nutrients WHERE nutrient_code = 'fiber' AND value IS NOT NULL"
        )
        with_micros = scalar(
            """SELECT COUNT(DISTINCT pn.product_id)
               FROM product_nutrients pn
               JOIN nutrients n ON n.code = pn.nutrient_code
               WHERE n.nutrient_group IN ('vitamin', 'mineral') AND pn.value IS NOT NULL"""
        )
        recipe_count = scalar("SELECT COUNT(*) FROM recipes")
        licenses = [
            {"code": r[0], "spdx_id": r[1], "redistribution_allowed": bool(r[2]), "attribution": r[3]}
            for r in conn.execute(
                """SELECT DISTINCT sl.code, sl.spdx_id, sl.redistribution_allowed, sl.attribution_text
                   FROM product_sources ps
                   JOIN source_licenses sl ON sl.code = ps.license_code
                   ORDER BY sl.code"""
            ).fetchall()
        ]
    finally:
        conn.close()

    sqlite_size = db_path.stat().st_size
    if gz_path is None:
        candidate = db_path.with_name(db_path.name + ".gz")
        gz_path = candidate if candidate.exists() else None
    gz_size = gz_path.stat().st_size if gz_path and gz_path.exists() else None

    report: dict[str, Any] = {
        "catalog_version": meta.get("catalog_version", "unknown"),
        "schema_version": meta.get("schema_version", "1.0.0"),
        "distribution_scope": meta.get("distribution_scope", "unknown"),
        "built_at_utc": meta.get("built_at_utc"),
        "sqlite_file": db_path.name,
        "sqlite_size_bytes": sqlite_size,
        "sqlite_sha256": _sha256_file(db_path),
        "compressed_size_bytes": gz_size,
        "compressed_sha256": _sha256_file(gz_path) if gz_path and gz_path.exists() else None,
        "total_products": total_products,
        "products_by_kind": by_kind,
        "products_by_source": by_source,
        "unique_valid_barcodes": unique_barcodes,
        "products_with_valid_barcode": products_with_barcode,
        "products_without_barcode": without_barcode,
        "products_with_ukrainian_name": ukrainian_names,
        "products_with_full_macros": with_full_macros,
        "products_with_kcal": with_kcal,
        "products_with_ingredients": with_ingredients,
        "products_with_allergens": with_allergens,
        "products_with_sugars": with_sugars,
        "products_with_salt_or_sodium": with_salt,
        "products_with_fiber": with_fiber,
        "products_with_micronutrients": with_micros,
        "ukrainian_recipes_count": recipe_count,
        "merged_duplicates": merged_duplicates if merged_duplicates is not None else int(meta.get("merged_duplicates", 0)),
        "conflicts_count": conflicts_count if conflicts_count is not None else int(meta.get("conflicts_count", 0)),
        "rejected_records": rejected_count or int(meta.get("rejected_count", 0)),
        "rejection_reasons": rejection_reasons or {},
        "licenses": licenses,
    }

    output_dir.mkdir(parents=True, exist_ok=True)
    json_path = output_dir / "quality_report.json"
    md_path = output_dir / "quality_report.md"
    json_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    md_lines = [
        f"# UAFoodDB Quality Report — v{report['catalog_version']}",
        "",
        f"- **Schema Version**: `{report['schema_version']}`",
        f"- **Distribution Scope**: `{report['distribution_scope']}`",
        f"- **Built At (UTC)**: `{report['built_at_utc']}`",
        f"- **SQLite Size**: `{sqlite_size:,}` bytes ({sqlite_size / (1024 * 1024):.2f} MiB)",
        f"- **Compressed Size**: `{gz_size:,}` bytes ({gz_size / (1024 * 1024):.2f} MiB)" if gz_size else "- **Compressed Size**: N/A",
        f"- **SQLite SHA-256**: `{report['sqlite_sha256']}`",
        "",
        "## Coverage Metrics",
        "",
        "| Metric | Count |",
        "|---|---:|",
        f"| Total products | {report['total_products']:,} |",
        f"| Unique verified GTIN barcodes | {report['unique_valid_barcodes']:,} |",
        f"| Products with verified barcode | {report['products_with_valid_barcode']:,} |",
        f"| Products without barcode | {report['products_without_barcode']:,} |",
        f"| Products with Ukrainian name | {report['products_with_ukrainian_name']:,} |",
        f"| Products with full macros (P/F/C) | {report['products_with_full_macros']:,} |",
        f"| Products with kcal | {report['products_with_kcal']:,} |",
        f"| Products with ingredients | {report['products_with_ingredients']:,} |",
        f"| Products with allergens | {report['products_with_allergens']:,} |",
        f"| Products with sugars | {report['products_with_sugars']:,} |",
        f"| Products with salt/sodium | {report['products_with_salt_or_sodium']:,} |",
        f"| Products with fiber | {report['products_with_fiber']:,} |",
        f"| Products with micronutrients | {report['products_with_micronutrients']:,} |",
        f"| Ukrainian recipes | {report['ukrainian_recipes_count']:,} |",
        f"| Merged duplicates | {report['merged_duplicates']:,} |",
        f"| Source conflicts recorded | {report['conflicts_count']:,} |",
        f"| Rejected records | {report['rejected_records']:,} |",
        "",
        "## Products by Source",
        "",
        "| Source | Products |",
        "|---|---:|",
    ]
    for src, cnt in report["products_by_source"].items():
        md_lines.append(f"| `{src}` | {cnt:,} |")

    if report["rejection_reasons"]:
        md_lines.extend(["", "## Rejection Reasons", "", "| Reason | Count |", "|---|---:|"])
        for reason, cnt in sorted(report["rejection_reasons"].items(), key=lambda x: -x[1]):
            md_lines.append(f"| `{reason}` | {cnt:,} |")

    md_lines.extend(["", "## Licenses & Attribution", ""])
    for lic in report["licenses"]:
        md_lines.append(f"- **{lic['code']}** (redistributable={lic['redistribution_allowed']}): {lic['attribution']}")

    md_path.write_text("\n".join(md_lines) + "\n", encoding="utf-8")
    return json_path, md_path, report
