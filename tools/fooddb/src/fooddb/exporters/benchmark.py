from __future__ import annotations

import json
import sqlite3
import time
from pathlib import Path
from typing import Any

from fooddb.normalization.text import normalize_uk_search_text
from fooddb.validation.security import sanitize_fts5_query


def _percentile(values: list[float], p: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    idx = min(len(ordered) - 1, int(round((p / 100.0) * (len(ordered) - 1))))
    return round(ordered[idx], 3)


def search_catalog_fts5(conn: sqlite3.Connection, query: str, limit: int = 10) -> list[dict[str, Any]]:
    """Execute ranked Ukrainian local search via FTS5 + exact/barcode precedence."""
    norm = normalize_uk_search_text(query)
    if not norm:
        return []

    # Direct barcode lookup if purely digits
    digits = "".join(ch for ch in query if ch.isdigit())
    if len(digits) >= 8 and digits == query.strip().replace("-", "").replace(" ", ""):
        rows = conn.execute(
            """SELECT v.id, v.slug, v.display_name_uk, v.brand_name, v.primary_barcode,
                      v.energy_kcal, v.proteins_g, v.fat_g, v.carbohydrates_g, v.trust_status
               FROM product_barcodes pb
               JOIN product_summary_v v ON v.id = pb.product_id
               WHERE pb.barcode = ?
               LIMIT ?""",
            (digits, limit),
        ).fetchall()
        if rows:
            return [
                {
                    "id": r[0], "slug": r[1], "name": r[2], "brand": r[3],
                    "barcode": r[4], "kcal": r[5], "proteins": r[6], "fat": r[7],
                    "carbs": r[8], "trust_status": r[9],
                }
                for r in rows
            ]

    fts_q = sanitize_fts5_query(query, prefix_last=True)
    if not fts_q:
        return []

    # Weighted BM25 across name (12), aliases (8), brand (7), category (2), ingredients (0.4), barcodes (15).
    # Compare against pre-normalized Unicode name_norm (SQLite lower() is ASCII-only and ignores Cyrillic case!).
    rows = conn.execute(
        """SELECT v.id, v.slug, v.display_name_uk, v.brand_name, v.primary_barcode,
                  v.energy_kcal, v.proteins_g, v.fat_g, v.carbohydrates_g, v.trust_status,
                  bm25(products_fts, 12.0, 8.0, 7.0, 2.0, 2.0, 0.4, 15.0) AS rank_score
           FROM products_fts
           JOIN product_summary_v v ON v.id = products_fts.product_id
           WHERE products_fts MATCH ?
           ORDER BY
               CASE
                   WHEN products_fts.name_norm = ? THEN 0
                   WHEN products_fts.name_norm LIKE ? || '%' THEN 1
                   WHEN products_fts.name_norm LIKE '%' || ? || '%' THEN 2
                   ELSE 3
               END,
               (rank_score - (v.ua_relevance_score * 0.25) + (v.trust_rank * 0.15)) ASC
           LIMIT ?""",
        (fts_q, norm, norm, norm, limit),
    ).fetchall()
    return [
        {
            "id": r[0], "slug": r[1], "name": r[2], "brand": r[3],
            "barcode": r[4], "kcal": r[5], "proteins": r[6], "fat": r[7],
            "carbs": r[8], "trust_status": r[9],
        }
        for r in rows
    ]


def run_catalog_benchmark(
    db_path: Path,
    basket_path: Path | None = None,
    output_path: Path | None = None,
) -> dict[str, Any]:
    """Measure barcode lookup p95, FTS5 search p95, and Top-5 hit rate on control queries & UA basket."""
    conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    try:
        # 1. Barcode latency benchmark (up to 100 real barcodes from DB)
        barcodes = [
            r[0]
            for r in conn.execute(
                "SELECT barcode FROM product_barcodes WHERE checksum_valid = 1 LIMIT 100"
            ).fetchall()
        ]
        bc_latencies: list[float] = []
        for bc in barcodes:
            t0 = time.perf_counter()
            conn.execute(
                "SELECT product_id FROM product_barcodes WHERE barcode = ? LIMIT 1",
                (bc,),
            ).fetchone()
            bc_latencies.append((time.perf_counter() - t0) * 1000.0)

        # 2. Text search benchmark on Ukrainian control queries & independent basket
        queries: list[dict[str, Any]] = []
        if basket_path and basket_path.exists():
            bdata = json.loads(basket_path.read_text(encoding="utf-8"))
            queries = bdata.get("control_queries", [])
        else:
            queries = [
                {"query": q, "expected_any": [q.split()[0]]}
                for q in [
                    "гречка", "гречана каша", "куряче філе", "буряк варений",
                    "творог", "сир кисломолочний", "м'ясо", "м’ясо", "борщ", "вареники",
                ]
            ]

        text_latencies: list[float] = []
        top5_hits = 0
        details: list[dict[str, Any]] = []

        for item in queries:
            q = item["query"]
            expected_any = [normalize_uk_search_text(e) for e in item.get("expected_any", [])]
            t0 = time.perf_counter()
            hits = search_catalog_fts5(conn, q, limit=5)
            ms = (time.perf_counter() - t0) * 1000.0
            text_latencies.append(ms)

            matched = False
            for h in hits:
                hay = normalize_uk_search_text(f"{h.get('name') or ''} {h.get('brand') or ''}")
                if not expected_any or any(exp in hay for exp in expected_any):
                    matched = True
                    break
            if matched and hits:
                top5_hits += 1
            details.append(
                {
                    "query": q,
                    "latency_ms": round(ms, 3),
                    "hit_count": len(hits),
                    "top5_matched": bool(matched and hits),
                    "top_result": hits[0]["name"] if hits else None,
                }
            )

        hit_rate = round((top5_hits / len(queries)) * 100.0, 2) if queries else 0.0
        result = {
            "db_path": str(db_path),
            "barcode_samples": len(bc_latencies),
            "barcode_p50_ms": _percentile(bc_latencies, 50),
            "barcode_p95_ms": _percentile(bc_latencies, 95),
            "barcode_target_p95_ms": 100.0,
            "text_queries_tested": len(queries),
            "text_p50_ms": _percentile(text_latencies, 50),
            "text_p95_ms": _percentile(text_latencies, 95),
            "text_target_p95_ms": 200.0,
            "top5_hits": top5_hits,
            "top5_hit_rate_pct": hit_rate,
            "top5_target_pct": 95.0,
            "details": details,
        }
        if output_path:
            output_path.parent.mkdir(parents=True, exist_ok=True)
            output_path.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
        return result
    finally:
        conn.close()
