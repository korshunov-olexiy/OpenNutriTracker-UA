from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from pathlib import Path
from typing import Any

from fooddb import SCHEMA_VERSION, __version__
from fooddb.deduplication import deduplicate_products
from fooddb.exporters import (
    SqliteCatalogBuilder,
    generate_quality_report,
    run_catalog_benchmark,
    verify_sqlite_catalog,
)
from fooddb.models import ProductRecord, SourceInfo
from fooddb.normalization.synonyms import SynonymDictionary
from fooddb.sources import (
    AtbAdapter,
    BaseSourceAdapter,
    BlsReferenceAdapter,
    OpenFoodFactsAdapter,
    SilpoAdapter,
    UkrainianRecipesAdapter,
    UsdaFdcAdapter,
    build_additional_store_adapters,
)
from fooddb.validation import validate_product

PACKAGE_ROOT = Path(__file__).resolve().parent.parent.parent
CONFIG_DIR = PACKAGE_ROOT / "config"


def build_adapter_registry(config_dir: Path = CONFIG_DIR) -> dict[str, BaseSourceAdapter]:
    usda_dict = config_dir / "ua_usda_dictionary.json"
    recipes_cfg = config_dir / "ua_dishes.json"
    registry: dict[str, BaseSourceAdapter] = {
        "usda_foundation": UsdaFdcAdapter("foundation", dictionary_path=usda_dict),
        "usda_sr_legacy": UsdaFdcAdapter("sr_legacy", dictionary_path=usda_dict),
        "openfoodfacts": OpenFoodFactsAdapter(supplement=config_dir / "off_ukraine.jsonl"),
        "bls_4_0": BlsReferenceAdapter(),
        "ua_recipes": UkrainianRecipesAdapter(recipes_cfg),
        "silpo": SilpoAdapter(),
        "atb": AtbAdapter(),
    }
    registry.update(build_additional_store_adapters())
    return registry


def _select_sources(
    registry: dict[str, BaseSourceAdapter],
    requested: list[str] | None,
    profile: str,
) -> list[BaseSourceAdapter]:
    if requested:
        selected: list[BaseSourceAdapter] = []
        for code in requested:
            if code not in registry:
                raise SystemExit(f"Unknown source: {code}. Available: {', '.join(sorted(registry))}")
            adapter = registry[code]
            if not adapter.allowed_for_profile(profile):
                raise SystemExit(
                    f"Source '{code}' is not allowed in profile '{profile}' "
                    f"(scope={adapter.source_info.distribution_scope}, blocked={adapter.blocked_reason})."
                )
            selected.append(adapter)
        return selected

    return [
        ad for ad in registry.values()
        if ad.enabled_by_default and ad.allowed_for_profile(profile)
    ]


def cmd_doctor(_args: argparse.Namespace) -> int:
    conn = sqlite3.connect(":memory:")
    conn.execute("CREATE VIRTUAL TABLE _t USING fts5(x)")
    conn.close()
    info = {
        "uafooddb_version": __version__,
        "schema_version": SCHEMA_VERSION,
        "python": sys.version.split()[0],
        "sqlite3": sqlite3.sqlite_version,
        "fts5": True,
        "config_dir": str(CONFIG_DIR),
        "config_dir_exists": CONFIG_DIR.exists(),
    }
    try:
        import duckdb
        info["duckdb"] = duckdb.__version__
    except ImportError:
        info["duckdb"] = None
    print(json.dumps(info, ensure_ascii=False, indent=2))
    return 0


def cmd_sources(args: argparse.Namespace) -> int:
    reg = build_adapter_registry(Path(args.config_dir))
    rows = []
    for code, ad in reg.items():
        rows.append(
            {
                "code": code,
                "name": ad.source_info.name,
                "license": ad.source_info.license_code,
                "redistribution_allowed": ad.license_info().redistribution_allowed,
                "scope": ad.source_info.distribution_scope,
                "enabled_by_default": ad.enabled_by_default,
                "blocked_reason": ad.blocked_reason,
                "notes": ad.source_info.notes,
            }
        )
    print(json.dumps(rows, ensure_ascii=False, indent=2))
    return 0


def cmd_fetch(args: argparse.Namespace) -> int:
    reg = build_adapter_registry(Path(args.config_dir))
    selected = _select_sources(reg, args.source, args.profile)
    data_dir = Path(args.data_dir)
    results: dict[str, list[str]] = {}
    for ad in selected:
        if args.dry_run:
            results[ad.source_info.code] = ad.discover(data_dir, limit=args.limit)
        else:
            paths = ad.fetch(data_dir, limit=args.limit, resume=args.resume)
            results[ad.source_info.code] = [str(p) for p in paths]
    print(json.dumps(results, ensure_ascii=False, indent=2))
    return 0


def _load_validate_dedup(
    args: argparse.Namespace,
) -> tuple[list[ProductRecord], dict[str, SourceInfo], int, dict[str, int], int, int]:
    config_dir = Path(args.config_dir)
    data_dir = Path(args.data_dir)
    reg = build_adapter_registry(config_dir)
    selected = _select_sources(reg, args.source, args.profile)

    # Order: basic reference sources first so ua_recipes can calculate from them
    ordered = sorted(
        selected,
        key=lambda a: 1 if a.source_info.code == "ua_recipes" else 0,
    )

    all_records: list[ProductRecord] = []
    active_sources: dict[str, SourceInfo] = {}
    ref_by_slug: dict[str, ProductRecord] = {}
    rejected = 0
    rejection_reasons: dict[str, int] = {}

    for ad in ordered:
        if ad.source_info.code == "ua_recipes":
            assert isinstance(ad, UkrainianRecipesAdapter)
            ad.set_reference_products(ref_by_slug)

        if args.fetch:
            raw_paths = ad.fetch(data_dir, limit=args.limit, resume=args.resume)
        else:
            # Locate existing downloaded raw files without hitting network
            if ad.source_info.code == "ua_recipes":
                raw_paths = [config_dir / "ua_dishes.json"]
            elif ad.source_info.code.startswith("usda_"):
                assert isinstance(ad, UsdaFdcAdapter)
                cand = data_dir / "usda" / ad.filename
                raw_paths = [cand] if cand.exists() else []
            elif ad.source_info.code == "openfoodfacts":
                off_dir = data_dir / "off"
                raw_paths = sorted(off_dir.glob("*.jsonl*")) if off_dir.exists() else []
            else:
                raw_paths = [Path(p) for p in ad.discover(data_dir, limit=args.limit) if Path(p).exists()]

        if not raw_paths:
            continue

        active_sources[ad.source_info.code] = ad.source_info
        for rec in ad.parse(raw_paths, limit=args.limit):
            outcome = validate_product(rec)
            if not outcome.valid:
                rejected += 1
                for err in outcome.hard_errors:
                    key = err.split(":")[0]
                    rejection_reasons[key] = rejection_reasons.get(key, 0) + 1
                continue
            if outcome.warnings:
                rec.conflict_notes.extend(outcome.warnings)
            all_records.append(rec)
            ref_by_slug[rec.slug] = rec

    dedup = deduplicate_products(all_records)
    products = dedup.products
    if getattr(args, "ua_only_usda", False):
        products = [
            p
            for p in products
            if not p.primary_source_code.startswith("usda_") or bool(p.name_uk)
        ]
    return (
        products,
        active_sources,
        rejected,
        rejection_reasons,
        dedup.merged_count,
        dedup.conflict_count,
    )


def cmd_build(args: argparse.Namespace) -> int:
    config_dir = Path(args.config_dir)
    products, active_sources, rejected, rej_reasons, merged, conflicts = _load_validate_dedup(args)
    if args.dry_run:
        print(
            json.dumps(
                {
                    "dry_run": True,
                    "profile": args.profile,
                    "products_ready": len(products),
                    "sources": sorted(active_sources.keys()),
                    "rejected": rejected,
                    "merged_duplicates": merged,
                    "conflicts": conflicts,
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return 0

    synonyms = (
        SynonymDictionary.from_json_file(config_dir / "ua_synonyms.json")
        if (config_dir / "ua_synonyms.json").exists()
        else SynonymDictionary()
    )
    builder = SqliteCatalogBuilder(
        synonyms=synonyms,
        allergens_path=config_dir / "allergens_efsa.json",
        additives_path=config_dir / "additives_efsa.json",
        weighted_rules_path=config_dir / "weighted_barcodes.json",
    )
    out_dir = Path(args.output)
    stats = builder.build(
        products,
        active_sources,
        out_dir,
        profile=args.profile,
        catalog_version=args.version,
        compress=not args.no_compress,
        rejected_count=rejected,
        merged_duplicates=merged,
        conflicts=conflicts,
        rejection_reasons=rej_reasons,
    )
    json_rep, md_rep, _rep = generate_quality_report(
        stats.db_path,
        out_dir,
        gz_path=stats.gz_path,
        rejected_count=rejected,
        rejection_reasons=rej_reasons,
        merged_duplicates=merged,
        conflicts_count=conflicts,
    )
    print(
        json.dumps(
            {
                "status": "ok",
                "db_path": str(stats.db_path),
                "gz_path": str(stats.gz_path) if stats.gz_path else None,
                "manifest_path": str(stats.manifest_path),
                "quality_report_json": str(json_rep),
                "quality_report_md": str(md_rep),
                "inserted_products": stats.inserted_products,
                "sqlite_size_bytes": stats.sqlite_size_bytes,
                "gz_size_bytes": stats.gz_size_bytes,
                "sha256_sqlite": stats.sha256_sqlite,
                "rejected_count": stats.rejected_count,
                "merged_duplicates": stats.merged_duplicates,
                "conflicts": stats.conflicts,
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


def cmd_report(args: argparse.Namespace) -> int:
    json_p, md_p, rep = generate_quality_report(Path(args.db), Path(args.output))
    print(json.dumps({"json": str(json_p), "markdown": str(md_p), "summary": rep}, ensure_ascii=False, indent=2))
    return 0


def cmd_verify(args: argparse.Namespace) -> int:
    res = verify_sqlite_catalog(Path(args.db), expected_profile=args.profile)
    print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0


def cmd_benchmark(args: argparse.Namespace) -> int:
    basket = Path(args.basket) if args.basket else (Path(args.config_dir) / "ua_benchmark_basket.json")
    out = Path(args.output) if args.output else None
    res = run_catalog_benchmark(Path(args.db), basket_path=basket, output_path=out)
    print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0


def _add_common_pipeline_flags(p: argparse.ArgumentParser) -> None:
    p.add_argument("--source", action="append", help="Specific source code (repeatable)")
    p.add_argument("--profile", choices=["public", "local_only"], default="public")
    p.add_argument("--data-dir", default=str(PACKAGE_ROOT / "data" / "raw"))
    p.add_argument("--config-dir", default=str(CONFIG_DIR))
    p.add_argument("--limit", type=int, default=None, help="Limit items per source for test runs")
    p.add_argument("--resume", action="store_true", default=True)
    p.add_argument("--no-resume", dest="resume", action="store_false")
    p.add_argument("--dry-run", action="store_true", default=False)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="fooddb", description="UAFoodDB Python ETL CLI")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("doctor", help="Check Python, SQLite FTS5, and optional parquet dependencies")

    p_src = sub.add_parser("sources", help="List all registered data sources and licensing status")
    p_src.add_argument("--config-dir", default=str(CONFIG_DIR))

    p_fetch = sub.add_parser("fetch", help="Download raw datasets for selected sources")
    _add_common_pipeline_flags(p_fetch)

    for stage_cmd in ("import", "normalize", "validate", "deduplicate"):
        p_st = sub.add_parser(stage_cmd, help=f"Run pipeline through {stage_cmd} stage (dry-run report)")
        _add_common_pipeline_flags(p_st)
        p_st.add_argument("--fetch", action="store_true", default=False)

    for build_cmd in ("build", "export"):
        p_b = sub.add_parser(build_cmd, help="Build and export UAFoodDB SQLite + FTS5 catalog")
        _add_common_pipeline_flags(p_b)
        p_b.add_argument("--fetch", action="store_true", default=False)
        p_b.add_argument("--output", default=str(PACKAGE_ROOT / "out"))
        p_b.add_argument("--version", default=None)
        p_b.add_argument("--no-compress", action="store_true", default=False)
        p_b.add_argument(
            "--ua-only-usda",
            action="store_true",
            default=False,
            help="Keep only Ukrainian-mapped USDA basic items (plus all OFF UA and UA recipes) for compact APK bundles",
        )

    p_rep = sub.add_parser("report", help="Generate JSON + Markdown quality report for an existing SQLite catalog")
    p_rep.add_argument("--db", required=True)
    p_rep.add_argument("--output", required=True)

    p_ver = sub.add_parser("verify", help="Verify SQLite integrity, schema, FTS5, and licensing compliance")
    p_ver.add_argument("--db", required=True)
    p_ver.add_argument("--profile", choices=["public", "local_only"], default=None)

    p_bench = sub.add_parser("benchmark", help="Benchmark barcode & Ukrainian FTS5 search latency and Top-5 hit rate")
    p_bench.add_argument("--db", required=True)
    p_bench.add_argument("--basket", default=None)
    p_bench.add_argument("--config-dir", default=str(CONFIG_DIR))
    p_bench.add_argument("--output", default=None)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command == "doctor":
        return cmd_doctor(args)
    if args.command == "sources":
        return cmd_sources(args)
    if args.command == "fetch":
        return cmd_fetch(args)
    if args.command in ("import", "normalize", "validate", "deduplicate"):
        args.dry_run = True
        args.output = str(PACKAGE_ROOT / "out")
        args.version = None
        args.no_compress = True
        return cmd_build(args)
    if args.command in ("build", "export"):
        return cmd_build(args)
    if args.command == "report":
        return cmd_report(args)
    if args.command == "verify":
        return cmd_verify(args)
    if args.command == "benchmark":
        return cmd_benchmark(args)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
