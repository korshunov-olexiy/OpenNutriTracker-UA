import 'package:flutter_test/flutter_test.dart';
import 'package:opennutritracker/core/utils/calc/nutrition_calculator.dart';

void main() {
  group('NutritionCalculator deterministic reference tests', () {
    test('scalePer100 preserves null and scales accurately', () {
      expect(NutritionCalculator.scalePer100(null, 150), isNull);
      expect(NutritionCalculator.scalePer100(250.0, 180.0), 450.0);
      expect(NutritionCalculator.scalePer100(2.8, 250.0), 7.0);
      expect(() => NutritionCalculator.scalePer100(100, -5), throwsArgumentError);
    });

    test('volumeMlToGrams requires known density', () {
      expect(NutritionCalculator.volumeMlToGrams(250, null), isNull);
      expect(NutritionCalculator.volumeMlToGrams(250, 0), isNull);
      expect(NutritionCalculator.volumeMlToGrams(250, 1.03), 257.5);
    });

    test('kcal <-> kJ and salt <-> sodium conversions match EU 1169/2011', () {
      expect(NutritionCalculator.kcalToKj(100), 418.4);
      expect(NutritionCalculator.kjToKcal(418.4), 100.0);
      expect(NutritionCalculator.saltGramsToSodiumMg(2.5), 1000.0);
      expect(NutritionCalculator.sodiumMgToSaltGrams(1000.0), 2.5);
    });

    test('mass unit conversions g / mg / ug are exact', () {
      expect(NutritionCalculator.convertMass(1.5, 'kg', 'g'), 1500.0);
      expect(NutritionCalculator.convertMass(500, 'mg', 'g'), 0.5);
      expect(NutritionCalculator.convertMass(100, 'ug', 'mg'), 0.1);
      expect(NutritionCalculator.convertMass(2.5, 'µg', 'ug'), 2.5);
    });

    test('EU 1169/2011 energy handles fiber, polyols, and alcohol', () {
      // 10g protein (40) + 20g carbs (80) + 5g fat (45) + 10g fiber (20) = 185 kcal
      expect(
        NutritionCalculator.computeEuEnergyKcal(
          proteinsG: 10,
          carbsG: 20,
          fatG: 5,
          fiberG: 10,
          carbsIncludeFiber: false,
        ),
        185.0,
      );
      // US/USDA carbs-include-fiber convention: 30g total carbs with 10g fiber -> 20g avail (80) + 10g fiber (20) = 100
      expect(
        NutritionCalculator.computeEuEnergyKcal(
          carbsG: 30,
          fiberG: 10,
          carbsIncludeFiber: true,
        ),
        100.0,
      );
      // Alcohol (7 kcal/g)
      expect(
        NutritionCalculator.computeEuEnergyKcal(carbsG: 1, alcoholG: 10),
        74.0,
      );
      // Polyols (2.4 kcal/g)
      expect(
        NutritionCalculator.computeEuEnergyKcal(carbsG: 50, polyolsG: 50),
        120.0,
      );
      // All unknown -> null (never 0)
      expect(NutritionCalculator.computeEuEnergyKcal(), isNull);
    });

    test('recipe calculation supports cookware tare, edible portion, and preserves missing nutrients', () {
      final summary = NutritionCalculator.calculateRecipe(
        ingredients: const [
          RecipeIngredientInput(
            name: 'Картопля',
            grossWeightG: 500,
            ediblePortionFactor: 0.8, // 400g net
            nutrientsPer100g: {
              'energy_kcal': 77.0,
              'proteins': 2.0,
              'carbohydrates': 17.0,
              'vitamin_d': null,
            },
          ),
          RecipeIngredientInput(
            name: 'Масло вершкове',
            grossWeightG: 50,
            ediblePortionFactor: 1.0, // 50g net
            nutrientsPer100g: {
              'energy_kcal': 717.0,
              'fat': 81.0,
              'vitamin_d': null,
            },
          ),
        ],
        servings: 3,
        cookwareTareG: 1200,
        grossCookedWithCookwareG: 1600, // 400g actual cooked yield
      );

      expect(summary.rawNetTotalG, 450.0);
      expect(summary.cookedYieldG, 400.0);
      // Total kcal = 4 * 77 + 0.5 * 717 = 308 + 358.5 = 666.5 kcal
      expect(summary.totalNutrients['energy_kcal'], 666.5);
      // Per 100g = 666.5 / 400 * 100 = 166.63 kcal
      expect(summary.per100gNutrients['energy_kcal'], 166.63);
      // Per serving = 666.5 / 3 = 222.17 kcal
      expect(summary.perServingNutrients['energy_kcal'], 222.17);
      // Unknown vitamin_d must NOT appear as 0.0
      expect(summary.per100gNutrients.containsKey('vitamin_d'), isFalse);
    });
  });
}
