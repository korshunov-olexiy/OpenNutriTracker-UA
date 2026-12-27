from __future__ import annotations

from dataclasses import dataclass, field

from fooddb.models import ProductRecord

# Official EU Regulation (EU) No 1169/2011 Annex XIV energy conversion factors (kcal/g)
FACTOR_PROTEIN_KCAL = 4.0
FACTOR_CARB_KCAL = 4.0
FACTOR_FAT_KCAL = 9.0
FACTOR_FIBER_KCAL = 2.0
FACTOR_POLYOLS_KCAL = 2.4
FACTOR_ALCOHOL_KCAL = 7.0

# Label rounding tolerance (absorbs EU/UA legal nutrition label rounding rules)
MACRO_SUM_TOLERANCE_G = 1.5
SUBSET_TOLERANCE_G = 1.0
ENERGY_RELATIVE_TOLERANCE = 0.25
ENERGY_ABSOLUTE_TOLERANCE_KCAL = 25.0


@dataclass
class ValidationOutcome:
    valid: bool
    hard_errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


def compute_eu_energy_kcal(
    proteins_g: float | None = None,
    carbs_g: float | None = None,
    fat_g: float | None = None,
    fiber_g: float | None = None,
    polyols_g: float | None = None,
    alcohol_g: float | None = None,
    carbs_include_fiber: bool = False,
) -> float | None:
    """Compute energy (kcal) using EU 1169/2011 factors, accounting for fiber, polyols, and alcohol."""
    if proteins_g is None and carbs_g is None and fat_g is None and alcohol_g is None:
        return None
    p = proteins_g or 0.0
    c = carbs_g or 0.0
    f = fat_g or 0.0
    fib = fiber_g or 0.0
    pol = polyols_g or 0.0
    alc = alcohol_g or 0.0

    # If carbohydrate figure includes dietary fiber (US/USDA convention), subtract fiber from 4 kcal/g carbs
    avail_carbs = max(0.0, c - fib) if carbs_include_fiber else c
    if pol > 0.0:
        avail_carbs = max(0.0, avail_carbs - pol)

    return round(
        p * FACTOR_PROTEIN_KCAL
        + avail_carbs * FACTOR_CARB_KCAL
        + f * FACTOR_FAT_KCAL
        + fib * FACTOR_FIBER_KCAL
        + pol * FACTOR_POLYOLS_KCAL
        + alc * FACTOR_ALCOHOL_KCAL,
        2,
    )


def _get_nutrient_val(product: ProductRecord, code: str, basis: str) -> float | None:
    nv = product.nutrients.get((code, basis))
    if nv is None:
        return None
    return nv.value


def validate_product(product: ProductRecord) -> ValidationOutcome:
    """Validate physical plausibility and data hygiene without equating NULL to zero."""
    hard_errors: list[str] = []
    warnings: list[str] = []

    if not product.name_uk and not product.name_orig:
        hard_errors.append("missing_product_name")

    basis = product.default_basis

    # Check negative values across all nutrients
    for (code, b), nv in product.nutrients.items():
        if nv.value is None:
            continue
        if nv.value < 0:
            hard_errors.append(f"negative_nutrient:{code}:{b}")

    kcal = _get_nutrient_val(product, "energy_kcal", basis)
    proteins = _get_nutrient_val(product, "proteins", basis)
    fat = _get_nutrient_val(product, "fat", basis)
    sat_fat = _get_nutrient_val(product, "saturated_fat", basis)
    carbs = _get_nutrient_val(product, "carbohydrates", basis)
    sugars = _get_nutrient_val(product, "sugars", basis)
    added_sugars = _get_nutrient_val(product, "added_sugars", basis)
    fiber = _get_nutrient_val(product, "fiber", basis)
    salt = _get_nutrient_val(product, "salt", basis)
    alcohol = _get_nutrient_val(product, "alcohol", basis)
    polyols = _get_nutrient_val(product, "polyols", basis)

    if basis in ("per_100g", "per_100ml"):
        if kcal is not None and kcal > 950.0:
            hard_errors.append(f"energy_exceeds_physical_max:{kcal}")
        if proteins is not None and proteins > 100.0 + MACRO_SUM_TOLERANCE_G:
            hard_errors.append(f"proteins_exceed_100g:{proteins}")
        if fat is not None and fat > 100.0 + MACRO_SUM_TOLERANCE_G:
            hard_errors.append(f"fat_exceeds_100g:{fat}")
        if carbs is not None and carbs > 100.0 + MACRO_SUM_TOLERANCE_G:
            hard_errors.append(f"carbs_exceed_100g:{carbs}")
        if salt is not None and salt > 100.5:
            hard_errors.append(f"salt_exceeds_100g:{salt}")

        if sugars is not None and carbs is not None and sugars > carbs + SUBSET_TOLERANCE_G:
            hard_errors.append(f"sugars_exceed_carbs:{sugars}>{carbs}")
        if added_sugars is not None and sugars is not None and added_sugars > sugars + SUBSET_TOLERANCE_G:
            hard_errors.append(f"added_sugars_exceed_sugars:{added_sugars}>{sugars}")
        if sat_fat is not None and fat is not None and sat_fat > fat + SUBSET_TOLERANCE_G:
            hard_errors.append(f"saturated_fat_exceeds_fat:{sat_fat}>{fat}")

        macro_sum = (proteins or 0.0) + (fat or 0.0) + (carbs or 0.0)
        if macro_sum > 100.0 + MACRO_SUM_TOLERANCE_G:
            hard_errors.append(f"macros_exceed_100g:{macro_sum:.2f}")

        # Energy coherence check (soft warning unless wildly impossible, preserving rounded labels)
        if kcal is not None and (proteins is not None or carbs is not None or fat is not None):
            eu_excl_fiber = compute_eu_energy_kcal(
                proteins, carbs, fat, fiber, polyols, alcohol, carbs_include_fiber=False
            )
            eu_incl_fiber = compute_eu_energy_kcal(
                proteins, carbs, fat, fiber, polyols, alcohol, carbs_include_fiber=True
            )
            diffs = [abs(kcal - c) for c in (eu_excl_fiber, eu_incl_fiber) if c is not None]
            if diffs:
                min_diff = min(diffs)
                allowed = max(ENERGY_ABSOLUTE_TOLERANCE_KCAL, kcal * ENERGY_RELATIVE_TOLERANCE)
                if min_diff > allowed:
                    warnings.append(f"energy_macro_mismatch:declared={kcal},diff={min_diff:.1f}")

    # Validate barcodes: reject invalid checksums if marked non-internal
    for bc in product.barcodes:
        if bc.barcode_type != "INTERNAL" and not bc.checksum_valid:
            hard_errors.append(f"invalid_gtin_checksum:{bc.barcode}")

    return ValidationOutcome(
        valid=len(hard_errors) == 0,
        hard_errors=hard_errors,
        warnings=warnings,
    )
