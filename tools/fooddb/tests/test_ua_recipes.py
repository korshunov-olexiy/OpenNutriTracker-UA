from pathlib import Path

import pytest

from fooddb.models import NutrientValue, ProductRecord
from fooddb.sources.ua_recipes import UkrainianRecipesAdapter

CONFIG_DIR = Path(__file__).resolve().parent.parent / "config"


def test_deterministic_recipe_calculation_math() -> None:
    # Build two synthetic reference ingredients (100g oat = 380 kcal, 100g water = 0 kcal)
    refs = {
        "oats-raw": ProductRecord(
            slug="oats-raw",
            product_kind="basic",
            name_uk="Вівсянка суха",
            primary_source_code="usda_sr_legacy",
            nutrients={
                ("energy_kcal", "per_100g"): NutrientValue("energy_kcal", 380.0, "kcal"),
                ("proteins", "per_100g"): NutrientValue("proteins", 13.0, "g"),
                ("fat", "per_100g"): NutrientValue("fat", 6.5, "g"),
                ("carbohydrates", "per_100g"): NutrientValue("carbohydrates", 67.0, "g"),
            },
        ),
        "water-drinking": ProductRecord(
            slug="water-drinking",
            product_kind="basic",
            name_uk="Вода",
            primary_source_code="usda_sr_legacy",
            nutrients={
                ("energy_kcal", "per_100g"): NutrientValue("energy_kcal", 0.0, "kcal"),
                ("proteins", "per_100g"): NutrientValue("proteins", 0.0, "g"),
                ("fat", "per_100g"): NutrientValue("fat", 0.0, "g"),
                ("carbohydrates", "per_100g"): NutrientValue("carbohydrates", 0.0, "g"),
            },
        ),
    }
    adapter = UkrainianRecipesAdapter(CONFIG_DIR / "ua_dishes.json", reference_products=refs)
    dish = adapter.calculate_dish(
        {
            "slug": "test-oatmeal",
            "name_uk": "Тестова вівсяна каша",
            "default_servings": 2,
            "cooked_yield_weight_g": 400,
            "ingredients": [
                {"ingredient_slug": "oats-raw", "gross_weight_g": 100, "edible_portion_factor": 1.0},
                {"ingredient_slug": "water-drinking", "gross_weight_g": 350, "edible_portion_factor": 1.0},
            ],
        },
        fetched_at="2026-12-27",
    )
    # 380 kcal total / 400g cooked yield = 95.0 kcal per 100g; 190.0 kcal per serving (2 servings)
    assert dish.nutrients[("energy_kcal", "per_100g")].value == 95.0
    assert dish.nutrients[("energy_kcal", "per_serving")].value == 190.0
    assert dish.nutrients[("proteins", "per_100g")].value == 3.25
    # Missing vitamin_d in ingredients must NOT become 0.0
    assert ("vitamin_d", "per_100g") not in dish.nutrients


def test_recipe_refuses_missing_reference_ingredient() -> None:
    adapter = UkrainianRecipesAdapter(CONFIG_DIR / "ua_dishes.json", reference_products={})
    with pytest.raises(KeyError):
        adapter.calculate_dish(
            {
                "slug": "broken-dish",
                "name_uk": "Неіснуючий інгредієнт",
                "ingredients": [{"ingredient_slug": "nonexistent", "gross_weight_g": 100}],
            },
            fetched_at="2026-12-27",
        )
