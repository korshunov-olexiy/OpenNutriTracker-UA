from __future__ import annotations

from dataclasses import dataclass, field

from fooddb.models import ProductRecord
from fooddb.normalization.text import normalize_uk_search_text


@dataclass
class DeduplicationResult:
    products: list[ProductRecord]
    merged_count: int = 0
    conflict_count: int = 0
    near_duplicate_candidates: list[tuple[str, str, str]] = field(default_factory=list)


def _merge_nutrient_maps(primary: ProductRecord, incoming: ProductRecord) -> int:
    """Merge nutrients per-key by trust_rank & verified_at, preserving conflicts transparently."""
    conflicts = 0
    for key, inc_val in incoming.nutrients.items():
        if inc_val.value is None:
            continue
        existing = primary.nutrients.get(key)
        if existing is None or existing.value is None:
            primary.nutrients[key] = inc_val
            continue

        # Detect meaningful discrepancy (>10% and >0.5 unit difference)
        diff = abs(existing.value - inc_val.value)
        denom = max(abs(existing.value), abs(inc_val.value), 1.0)
        if diff > 0.5 and (diff / denom) > 0.10:
            conflicts += 1
            note = (
                f"nutrient_conflict:{key[0]}({key[1]}):"
                f"{existing.source_code}={existing.value} vs {inc_val.source_code}={inc_val.value}"
            )
            if note not in primary.conflict_notes:
                primary.conflict_notes.append(note)

        # Pick higher-trust source (lower trust_rank number), or newer verified_at on tie
        inc_better = (inc_val.trust_rank < existing.trust_rank) or (
            inc_val.trust_rank == existing.trust_rank
            and (inc_val.verified_at or "") > (existing.verified_at or "")
        )
        if inc_better:
            primary.nutrients[key] = inc_val
    return conflicts


def _can_safely_merge_no_barcode(a: ProductRecord, b: ProductRecord) -> bool:
    """Strict non-fuzzy identity rule: NEVER merge differing fat %, state, brand, or weight."""
    if a.product_kind != b.product_kind:
        return False
    if a.preparation_state != b.preparation_state:
        return False
    if a.fat_percent != b.fat_percent:
        return False
    if normalize_uk_search_text(a.brand or "") != normalize_uk_search_text(b.brand or ""):
        return False
    if normalize_uk_search_text(a.display_name()) != normalize_uk_search_text(b.display_name()):
        return False
    if a.net_weight_g is not None and b.net_weight_g is not None:
        if abs(a.net_weight_g - b.net_weight_g) > max(2.0, a.net_weight_g * 0.02):
            return False
    return True


def _merge_records(primary: ProductRecord, incoming: ProductRecord) -> int:
    conflicts = _merge_nutrient_maps(primary, incoming)

    # Prefer Ukrainian name if primary lacks one
    if not primary.name_uk and incoming.name_uk:
        primary.name_uk = incoming.name_uk
    if not primary.name_orig and incoming.name_orig:
        primary.name_orig = incoming.name_orig
    if not primary.brand and incoming.brand:
        primary.brand = incoming.brand
    if not primary.manufacturer and incoming.manufacturer:
        primary.manufacturer = incoming.manufacturer
    if not primary.country_of_origin and incoming.country_of_origin:
        primary.country_of_origin = incoming.country_of_origin
    if not primary.ingredients_text_uk and incoming.ingredients_text_uk:
        primary.ingredients_text_uk = incoming.ingredients_text_uk
    if not primary.ingredients_text_orig and incoming.ingredients_text_orig:
        primary.ingredients_text_orig = incoming.ingredients_text_orig
    if primary.net_weight_g is None and incoming.net_weight_g is not None:
        primary.net_weight_g = incoming.net_weight_g
    if primary.net_volume_ml is None and incoming.net_volume_ml is not None:
        primary.net_volume_ml = incoming.net_volume_ml

    # Union aliases, barcodes, allergens, additives, portions, countries, source_records
    seen_aliases = {normalize_uk_search_text(a) for a, _ in primary.aliases}
    for alias, atype in incoming.aliases:
        norm = normalize_uk_search_text(alias)
        if norm and norm not in seen_aliases:
            primary.aliases.append((alias, atype))
            seen_aliases.add(norm)

    seen_barcodes = {b.barcode for b in primary.barcodes}
    for bc in incoming.barcodes:
        if bc.barcode not in seen_barcodes:
            primary.barcodes.append(bc)
            seen_barcodes.add(bc.barcode)

    for a in incoming.allergens_contains:
        if a not in primary.allergens_contains:
            primary.allergens_contains.append(a)
    for a in incoming.allergens_may_contain:
        if a not in primary.allergens_may_contain:
            primary.allergens_may_contain.append(a)
    for ad in incoming.additives:
        if ad not in primary.additives:
            primary.additives.append(ad)
    for c in incoming.countries_sold:
        if c not in primary.countries_sold:
            primary.countries_sold.append(c)

    seen_portions = {(p.label_uk, p.gram_weight, p.ml_volume) for p in primary.portions}
    for p in incoming.portions:
        sig = (p.label_uk, p.gram_weight, p.ml_volume)
        if sig not in seen_portions:
            primary.portions.append(p)
            seen_portions.add(sig)

    for sr in incoming.source_records:
        if conflicts > 0:
            sr.conflict_flags.extend(primary.conflict_notes[-conflicts:])
        primary.source_records.append(sr)

    primary.ua_relevance_score = max(primary.ua_relevance_score, incoming.ua_relevance_score)
    if incoming.trust_rank < primary.trust_rank:
        primary.trust_rank = incoming.trust_rank
        primary.trust_status = incoming.trust_status
    if conflicts > 0 and primary.trust_status not in ("verified_label", "manufacturer"):
        primary.trust_status = "conflicting"
    return conflicts


def deduplicate_products(records: list[ProductRecord]) -> DeduplicationResult:
    """Deduplicate by verified GTIN or strict exact identity (never unsafe fuzzy auto-merge)."""
    # Sort so higher-trust records become primary first
    ordered = sorted(records, key=lambda r: (r.trust_rank, -(r.ua_relevance_score), r.slug))

    by_gtin: dict[str, ProductRecord] = {}
    by_exact_key: dict[tuple[str, str, str, float | None, str], ProductRecord] = {}
    by_name_bucket: dict[str, list[ProductRecord]] = {}
    kept: list[ProductRecord] = []

    merged_count = 0
    conflict_count = 0
    near_candidates: list[tuple[str, str, str]] = []

    for rec in ordered:
        valid_gtins = [b.barcode for b in rec.barcodes if b.checksum_valid and b.barcode_type != "INTERNAL"]
        matched_primary: ProductRecord | None = None

        # 1. Verified GTIN match
        for gtin in valid_gtins:
            if gtin in by_gtin:
                matched_primary = by_gtin[gtin]
                break

        # 2. Strict composite key match (only when no conflicting GTINs)
        exact_key = (
            rec.product_kind,
            normalize_uk_search_text(rec.display_name()),
            normalize_uk_search_text(rec.brand or ""),
            rec.fat_percent,
            rec.preparation_state,
        )
        if matched_primary is None and not valid_gtins and exact_key in by_exact_key:
            candidate = by_exact_key[exact_key]
            if _can_safely_merge_no_barcode(candidate, rec):
                matched_primary = candidate

        if matched_primary is not None:
            merged_count += 1
            conflict_count += _merge_records(matched_primary, rec)
            for gtin in valid_gtins:
                by_gtin.setdefault(gtin, matched_primary)
            continue

        # Record near-duplicate candidates (same name+brand, different fat/state) WITHOUT merging
        bucket_key = f"{normalize_uk_search_text(rec.brand or '')}|{normalize_uk_search_text(rec.display_name())}"
        for existing in by_name_bucket.get(bucket_key, []):
            if existing.fat_percent != rec.fat_percent or existing.preparation_state != rec.preparation_state:
                near_candidates.append((existing.slug, rec.slug, "different_fat_or_state_kept_separate"))

        kept.append(rec)
        for gtin in valid_gtins:
            by_gtin[gtin] = rec
        by_exact_key.setdefault(exact_key, rec)
        by_name_bucket.setdefault(bucket_key, []).append(rec)

    return DeduplicationResult(
        products=kept,
        merged_count=merged_count,
        conflict_count=conflict_count,
        near_duplicate_candidates=near_candidates,
    )
