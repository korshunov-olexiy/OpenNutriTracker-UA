from fooddb.deduplication import deduplicate_products
from fooddb.models import BarcodeRecord, NutrientValue, ProductRecord, SourceRecord, TrustStatus
from fooddb.normalization.barcode import compute_gtin_check_digit
from fooddb.validation import compute_eu_energy_kcal, validate_product


def _make_ean(prefix12: str) -> str:
    return prefix12 + str(compute_gtin_check_digit(prefix12))


def test_eu_energy_accounts_for_fiber_polyols_and_alcohol() -> None:
    # 10g protein (40) + 20g avail carbs (80) + 5g fat (45) + 10g fiber (20) = 185 kcal
    kcal = compute_eu_energy_kcal(proteins_g=10, carbs_g=20, fat_g=5, fiber_g=10, carbs_include_fiber=False)
    assert kcal == 185.0

    # Dry wine: 10g alcohol = 70 kcal
    wine = compute_eu_energy_kcal(proteins_g=0, carbs_g=1, fat_g=0, alcohol_g=10)
    assert wine == 74.0

    # Sugar-free gum with polyols: 60g polyols * 2.4 = 144 kcal
    gum = compute_eu_energy_kcal(carbs_g=60, polyols_g=60, carbs_include_fiber=False)
    assert gum == 144.0


def test_null_is_never_equated_to_zero_and_plausibility_checked() -> None:
    good = ProductRecord(
        slug="milk-2-6",
        product_kind="packaged",
        name_uk="Молоко 2,6%",
        primary_source_code="openfoodfacts",
        nutrients={
            ("energy_kcal", "per_100g"): NutrientValue("energy_kcal", 53.0, "kcal"),
            ("proteins", "per_100g"): NutrientValue("proteins", 2.8, "g"),
            ("fat", "per_100g"): NutrientValue("fat", 2.6, "g"),
            ("carbohydrates", "per_100g"): NutrientValue("carbohydrates", 4.7, "g"),
            ("iron", "per_100g"): NutrientValue("iron", None, "mg", data_status=TrustStatus.NO_INFO.value),
        },
    )
    res = validate_product(good)
    assert res.valid is True
    assert good.nutrients[("iron", "per_100g")].value is None

    # Physically impossible: sugars > carbs
    bad = ProductRecord(
        slug="bad-sugar",
        product_kind="packaged",
        name_uk="Некоректний продукт",
        primary_source_code="openfoodfacts",
        nutrients={
            ("carbohydrates", "per_100g"): NutrientValue("carbohydrates", 5.0, "g"),
            ("sugars", "per_100g"): NutrientValue("sugars", 15.0, "g"),
        },
    )
    bad_res = validate_product(bad)
    assert bad_res.valid is False
    assert any("sugars_exceed_carbs" in e for e in bad_res.hard_errors)


def test_dedup_merges_gtin_and_preserves_conflicts_but_never_merges_different_fat() -> None:
    ean = _make_ean("482002470001")
    r_label = ProductRecord(
        slug="off-milk-2-6",
        product_kind="packaged",
        name_uk="Молоко Яготинське 2,6%",
        brand="Яготинське",
        fat_percent=2.6,
        trust_status=TrustStatus.VERIFIED_LABEL.value,
        trust_rank=1,
        primary_source_code="openfoodfacts",
        barcodes=[BarcodeRecord(ean, "EAN-13", True, True, "openfoodfacts")],
        nutrients={
            ("energy_kcal", "per_100g"): NutrientValue("energy_kcal", 53.0, "kcal", source_code="openfoodfacts", trust_rank=1),
            ("proteins", "per_100g"): NutrientValue("proteins", 2.8, "g", source_code="openfoodfacts", trust_rank=1),
        },
        source_records=[SourceRecord("openfoodfacts", ean, fetched_at="2026-12-27")],
    )
    r_alt = ProductRecord(
        slug="alt-milk-2-6",
        product_kind="packaged",
        name_uk="Молоко Яготинське 2.6%",
        brand="Яготинське",
        fat_percent=2.6,
        trust_status=TrustStatus.UNVERIFIED.value,
        trust_rank=6,
        primary_source_code="openfoodfacts",
        barcodes=[BarcodeRecord(ean, "EAN-13", True, True, "openfoodfacts")],
        nutrients={
            # Conflicting kcal value (70 vs 53)
            ("energy_kcal", "per_100g"): NutrientValue("energy_kcal", 70.0, "kcal", source_code="alt", trust_rank=6),
            ("fat", "per_100g"): NutrientValue("fat", 2.6, "g", source_code="alt", trust_rank=6),
        },
        source_records=[SourceRecord("openfoodfacts", f"dup-{ean}", fetched_at="2026-12-20")],
    )
    # Different fat % (3.2%) without barcode must NEVER be merged with 2.6%
    r_fat32 = ProductRecord(
        slug="milk-3-2",
        product_kind="packaged",
        name_uk="Молоко Яготинське",
        brand="Яготинське",
        fat_percent=3.2,
        primary_source_code="openfoodfacts",
        nutrients={("fat", "per_100g"): NutrientValue("fat", 3.2, "g")},
    )
    r_fat26_nobc = ProductRecord(
        slug="milk-2-6-nobc",
        product_kind="packaged",
        name_uk="Молоко Яготинське",
        brand="Яготинське",
        fat_percent=2.6,
        primary_source_code="openfoodfacts",
        nutrients={("fat", "per_100g"): NutrientValue("fat", 2.6, "g")},
    )

    res = deduplicate_products([r_label, r_alt, r_fat32, r_fat26_nobc])
    assert res.merged_count == 1
    assert res.conflict_count == 1
    assert len(res.products) == 3  # 2.6% merged by GTIN + separate 3.2% + separate no-barcode 2.6%

    merged = next(p for p in res.products if p.slug == "off-milk-2-6")
    # Higher-trust label value (53.0) wins, conflict preserved, missing fat filled in (2.6)
    assert merged.nutrients[("energy_kcal", "per_100g")].value == 53.0
    assert merged.nutrients[("fat", "per_100g")].value == 2.6
    assert any("energy_kcal" in n for n in merged.conflict_notes)
