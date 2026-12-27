from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

from fooddb.models import (
    NutrientValue,
    PortionRecord,
    ProductRecord,
    RecipeIngredientSpec,
    RecipeMetadata,
    SourceInfo,
    SourceRecord,
    TrustStatus,
)
from fooddb.normalization.units import kcal_to_kj, sodium_mg_to_salt_g
from fooddb.sources.base import BaseSourceAdapter

TRACKED_RECIPE_NUTRIENTS: list[tuple[str, str]] = [
    ("energy_kcal", "kcal"),
    ("proteins", "g"),
    ("fat", "g"),
    ("saturated_fat", "g"),
    ("monounsaturated_fat", "g"),
    ("polyunsaturated_fat", "g"),
    ("carbohydrates", "g"),
    ("sugars", "g"),
    ("fiber", "g"),
    ("sodium", "mg"),
    ("cholesterol", "mg"),
    ("calcium", "mg"),
    ("iron", "mg"),
    ("magnesium", "mg"),
    ("potassium", "mg"),
    ("zinc", "mg"),
    ("vitamin_a", "ug"),
    ("vitamin_c", "mg"),
    ("vitamin_b6", "mg"),
    ("vitamin_b12", "ug"),
]


class UkrainianRecipesAdapter(BaseSourceAdapter):
    """Deterministic Ukrainian dishes catalog computed STRICTLY from reference ingredients.
    Zero fabricated kcal or macro numbers: every dish nutrient is summed from net ingredient weights
    and divided by actual cooked yield weight."""

    source_info = SourceInfo(
        code="ua_recipes",
        name="UAFoodDB Українські страви (розрахунок з довідникових інгредієнтів)",
        homepage_url=None,
        license_code="GPL-3.0",
        distribution_scope="public",
        default_trust_rank=5,
        notes="Calculated transparently from USDA CC0 reference ingredients using net edible weights and cooked yield.",
    )

    def __init__(self, recipes_config_path: Path, reference_products: dict[str, ProductRecord] | None = None) -> None:
        self.recipes_config_path = recipes_config_path
        self.reference_products = reference_products or {}

    def set_reference_products(self, products_by_slug: dict[str, ProductRecord]) -> None:
        self.reference_products = products_by_slug

    def discover(self, data_dir: Path, limit: int | None = None) -> list[str]:
        return [str(self.recipes_config_path)]

    def fetch(self, data_dir: Path, *, limit: int | None = None, resume: bool = True) -> list[Path]:
        return [self.recipes_config_path]

    def calculate_dish(self, dish_spec: dict[str, Any], fetched_at: str) -> ProductRecord:
        slug = dish_spec["slug"]
        name_uk = dish_spec["name_uk"]
        name_en = dish_spec.get("name_en", name_uk)
        dish_category = dish_spec.get("dish_category", "Українські страви")
        servings = float(dish_spec.get("default_servings", 4.0))
        yield_factor = float(dish_spec.get("yield_factor", 1.0))
        cookware_tare_g = dish_spec.get("cookware_tare_g")
        notes_uk = dish_spec.get("notes_uk", "")
        aliases = [(a, "synonym") for a in dish_spec.get("aliases", [])]

        ing_specs: list[RecipeIngredientSpec] = []
        raw_net_total_g = 0.0
        totals: dict[str, float] = {}
        coverage: dict[str, int] = {}
        ing_count = len(dish_spec.get("ingredients", []))
        ing_names_uk: list[str] = []

        for ing in dish_spec["ingredients"]:
            ing_slug = ing["ingredient_slug"]
            ref = self.reference_products.get(ing_slug)
            if ref is None:
                raise KeyError(
                    f"Recipe '{slug}' references missing ingredient slug '{ing_slug}'. "
                    "Never fabricate nutrition; load reference ingredients first."
                )
            gross_g = float(ing["gross_weight_g"])
            edible = float(ing.get("edible_portion_factor", 1.0))
            net_g = round(gross_g * edible, 2)
            raw_net_total_g += net_g
            ing_name = ing.get("name_uk") or ref.name_uk or ref.display_name()
            ing_names_uk.append(f"{ing_name} ({net_g:g} г)")
            ing_specs.append(
                RecipeIngredientSpec(
                    ingredient_slug=ing_slug,
                    ingredient_name_uk=ing_name,
                    gross_weight_g=gross_g,
                    edible_portion_factor=edible,
                    state=ing.get("state", ref.preparation_state),
                )
            )
            factor = net_g / 100.0
            for n_code, _unit in TRACKED_RECIPE_NUTRIENTS:
                nv = ref.nutrients.get((n_code, ref.default_basis))
                if nv is not None and nv.value is not None:
                    totals[n_code] = totals.get(n_code, 0.0) + nv.value * factor
                    coverage[n_code] = coverage.get(n_code, 0) + 1

        cooked_yield_g = round(
            float(dish_spec.get("cooked_yield_weight_g") or (raw_net_total_g * yield_factor)),
            2,
        )
        if cooked_yield_g <= 0:
            raise ValueError(f"Recipe '{slug}' cooked_yield_weight_g must be positive.")

        serving_weight_g = round(cooked_yield_g / servings, 1) if servings > 0 else 250.0
        nutrients: dict[tuple[str, str], NutrientValue] = {}

        for n_code, unit in TRACKED_RECIPE_NUTRIENTS:
            # Never equate missing micronutrients to 0: emit only when data exists
            if n_code not in totals or coverage.get(n_code, 0) == 0:
                continue
            per_100g = round((totals[n_code] / cooked_yield_g) * 100.0, 2)
            per_serving = round(totals[n_code] / servings, 2) if servings > 0 else None
            # Full macro coverage = calculated; partial micronutrient coverage = estimated
            status = (
                TrustStatus.CALCULATED.value
                if coverage[n_code] >= max(1, int(ing_count * 0.7))
                else TrustStatus.ESTIMATED.value
            )
            nutrients[(n_code, "per_100g")] = NutrientValue(
                nutrient_code=n_code,
                value=per_100g,
                unit=unit,
                basis="per_100g",
                data_status=status,
                source_code=self.source_info.code,
                verified_at=fetched_at,
                trust_rank=self.source_info.default_trust_rank,
            )
            if per_serving is not None:
                nutrients[(n_code, "per_serving")] = NutrientValue(
                    nutrient_code=n_code,
                    value=per_serving,
                    unit=unit,
                    basis="per_serving",
                    data_status=status,
                    source_code=self.source_info.code,
                    verified_at=fetched_at,
                    trust_rank=self.source_info.default_trust_rank,
                )

        if ("energy_kcal", "per_100g") in nutrients:
            kcal_100 = nutrients[("energy_kcal", "per_100g")].value
            if kcal_100 is not None:
                nutrients[("energy_kj", "per_100g")] = NutrientValue(
                    nutrient_code="energy_kj",
                    value=kcal_to_kj(kcal_100),
                    unit="kJ",
                    basis="per_100g",
                    data_status=TrustStatus.CALCULATED.value,
                    source_code=self.source_info.code,
                    verified_at=fetched_at,
                    trust_rank=self.source_info.default_trust_rank,
                )
        if ("sodium", "per_100g") in nutrients:
            sod_100 = nutrients[("sodium", "per_100g")].value
            if sod_100 is not None:
                nutrients[("salt", "per_100g")] = NutrientValue(
                    nutrient_code="salt",
                    value=sodium_mg_to_salt_g(sod_100),
                    unit="g",
                    basis="per_100g",
                    data_status=TrustStatus.CALCULATED.value,
                    source_code=self.source_info.code,
                    verified_at=fetched_at,
                    trust_rank=self.source_info.default_trust_rank,
                )

        portions = [
            PortionRecord(
                label_uk=f"1 порція ({serving_weight_g:g} г)",
                label_en=f"1 serving ({serving_weight_g:g} g)",
                unit_type="serving",
                quantity=1.0,
                gram_weight=serving_weight_g,
                is_default=True,
                source_code=self.source_info.code,
            ),
            PortionRecord(
                label_uk=f"Весь вихід ({cooked_yield_g:g} г)",
                label_en=f"Full batch ({cooked_yield_g:g} g)",
                unit_type="bowl",
                quantity=servings,
                gram_weight=cooked_yield_g,
                is_default=False,
                source_code=self.source_info.code,
            ),
        ]

        return ProductRecord(
            slug=slug,
            product_kind="recipe",
            name_uk=name_uk,
            name_orig=name_en,
            lang_orig="en",
            aliases=aliases,
            categories=[("ukrainski-stravy", "Українські страви", "Ukrainian Dishes")],
            country_of_origin="UA",
            countries_sold=["UKRAINE"],
            net_weight_g=cooked_yield_g,
            default_basis="per_100g",
            preparation_state="ready",
            trust_status=TrustStatus.CALCULATED.value,
            trust_rank=self.source_info.default_trust_rank,
            ua_relevance_score=12.0,
            verified_at=fetched_at,
            nutrients=nutrients,
            ingredients_text_uk=", ".join(ing_names_uk),
            portions=portions,
            primary_source_code=self.source_info.code,
            recipe=RecipeMetadata(
                dish_category=dish_category,
                default_servings=servings,
                raw_total_weight_g=round(raw_net_total_g, 2),
                cooked_yield_weight_g=cooked_yield_g,
                yield_factor=round(cooked_yield_g / raw_net_total_g, 4) if raw_net_total_g > 0 else yield_factor,
                cookware_tare_g=float(cookware_tare_g) if cookware_tare_g is not None else None,
                notes_uk=notes_uk,
                ingredients=ing_specs,
                variants=dish_spec.get("variants", []),
            ),
            source_records=[
                SourceRecord(
                    source_code=self.source_info.code,
                    external_id=slug,
                    fetched_at=fetched_at,
                    raw_summary={
                        "ingredient_count": ing_count,
                        "raw_net_total_g": round(raw_net_total_g, 2),
                        "cooked_yield_weight_g": cooked_yield_g,
                    },
                )
            ],
        )

    def parse(self, raw_paths: list[Path], *, limit: int | None = None) -> Iterator[ProductRecord]:
        fetched_at = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        yielded = 0
        for path in raw_paths:
            if not path.exists():
                continue
            data = json.loads(path.read_text(encoding="utf-8"))
            for dish in data.get("dishes", []):
                yield self.calculate_dish(dish, fetched_at)
                yielded += 1
                if limit is not None and yielded >= limit:
                    return
