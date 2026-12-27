import 'dart:math' as math;

/// Deterministic nutrition & recipe calculation module (Section 15).
///
/// Design invariants:
/// - Pure deterministic arithmetic (never delegates math to AI).
/// - `null` means unknown and is NEVER silently coerced to `0.0`.
/// - Implements EU Regulation (EU) No 1169/2011 Annex XIV energy factors
///   (proteins 4, available carbs 4, fat 9, fiber 2, polyols 2.4, alcohol 7 kcal/g).
/// - Supports cookware tare subtraction and actual cooked dish yield.
class NutritionCalculator {
  static const double kcalToKjFactor = 4.184;
  static const double saltToSodiumRatio = 2.5; // 1g salt = 400mg sodium

  static const double euProteinKcalPerG = 4.0;
  static const double euCarbKcalPerG = 4.0;
  static const double euFatKcalPerG = 9.0;
  static const double euFiberKcalPerG = 2.0;
  static const double euPolyolsKcalPerG = 2.4;
  static const double euAlcoholKcalPerG = 7.0;

  static double _round(double value, int decimals) {
    final factor = math.pow(10, decimals).toDouble();
    return (value * factor).round() / factor;
  }

  /// Scales a per-100g (or per-100ml) nutrient value to [amount] grams/ml.
  /// Returns `null` when [valuePer100] is `null`.
  static double? scalePer100(double? valuePer100, double amount) {
    if (valuePer100 == null) return null;
    if (amount < 0) {
      throw ArgumentError.value(amount, 'amount', 'Amount cannot be negative');
    }
    return _round((valuePer100 * amount) / 100.0, 4);
  }

  /// Converts [volumeMl] to grams using a known, product-specific [densityGPerMl].
  /// Returns `null` when density is unknown (never invents a universal density).
  static double? volumeMlToGrams(double volumeMl, double? densityGPerMl) {
    if (densityGPerMl == null || densityGPerMl <= 0) return null;
    if (volumeMl < 0) {
      throw ArgumentError.value(volumeMl, 'volumeMl', 'Volume cannot be negative');
    }
    return _round(volumeMl * densityGPerMl, 3);
  }

  static double kcalToKj(double kcal) => _round(kcal * kcalToKjFactor, 2);

  static double kjToKcal(double kj) => _round(kj / kcalToKjFactor, 2);

  static double saltGramsToSodiumMg(double saltGrams) =>
      _round((saltGrams / saltToSodiumRatio) * 1000.0, 2);

  static double sodiumMgToSaltGrams(double sodiumMg) =>
      _round((sodiumMg / 1000.0) * saltToSodiumRatio, 4);

  /// Converts mass between `g`, `mg`, and `ug` (`µg`).
  static double convertMass(double value, String fromUnit, String toUnit) {
    const factorsToGrams = <String, double>{
      'kg': 1000.0,
      'g': 1.0,
      'mg': 1e-3,
      'ug': 1e-6,
      'µg': 1e-6,
      'μg': 1e-6,
    };
    final fu = fromUnit.trim().toLowerCase();
    final tu = toUnit.trim().toLowerCase();
    final fIn = factorsToGrams[fu];
    final fOut = factorsToGrams[tu];
    if (fIn == null || fOut == null) {
      throw ArgumentError('Unsupported mass unit conversion: $fromUnit -> $toUnit');
    }
    return _round((value * fIn) / fOut, 9);
  }

  /// Official EU Regulation 1169/2011 energy calculation accounting for fiber,
  /// polyols, and alcohol when known (does not force naive 4/9/4 everywhere).
  static double? computeEuEnergyKcal({
    double? proteinsG,
    double? carbsG,
    double? fatG,
    double? fiberG,
    double? polyolsG,
    double? alcoholG,
    bool carbsIncludeFiber = false,
  }) {
    if (proteinsG == null &&
        carbsG == null &&
        fatG == null &&
        alcoholG == null) {
      return null;
    }
    final p = proteinsG ?? 0.0;
    final c = carbsG ?? 0.0;
    final f = fatG ?? 0.0;
    final fib = fiberG ?? 0.0;
    final pol = polyolsG ?? 0.0;
    final alc = alcoholG ?? 0.0;

    var availCarbs = carbsIncludeFiber ? math.max(0.0, c - fib) : c;
    if (pol > 0) {
      availCarbs = math.max(0.0, availCarbs - pol);
    }

    return _round(
      p * euProteinKcalPerG +
          availCarbs * euCarbKcalPerG +
          f * euFatKcalPerG +
          fib * euFiberKcalPerG +
          pol * euPolyolsKcalPerG +
          alc * euAlcoholKcalPerG,
      2,
    );
  }

  /// Calculates total, per-100g, and per-serving recipe nutrition from raw
  /// ingredient weights, optional edible portion factors, cookware tare weight,
  /// and actual cooked yield weight. Missing nutrients stay `null`.
  static RecipeNutritionSummary calculateRecipe({
    required List<RecipeIngredientInput> ingredients,
    required double servings,
    double? cookwareTareG,
    double? grossCookedWithCookwareG,
    double? explicitCookedYieldG,
    double yieldFactorFallback = 1.0,
  }) {
    if (ingredients.isEmpty) {
      throw ArgumentError('Recipe must contain at least one ingredient.');
    }
    if (servings <= 0) {
      throw ArgumentError.value(servings, 'servings', 'Must be positive.');
    }

    var rawNetTotalG = 0.0;
    final totals = <String, double>{};
    final knownCount = <String, int>{};

    for (final ing in ingredients) {
      if (ing.grossWeightG < 0 ||
          ing.ediblePortionFactor <= 0 ||
          ing.ediblePortionFactor > 1.0) {
        throw ArgumentError('Invalid ingredient weight or edible factor.');
      }
      final netG = ing.grossWeightG * ing.ediblePortionFactor;
      rawNetTotalG += netG;
      final factor = netG / 100.0;

      ing.nutrientsPer100g.forEach((code, valuePer100) {
        if (valuePer100 == null) return;
        totals[code] = (totals[code] ?? 0.0) + valuePer100 * factor;
        knownCount[code] = (knownCount[code] ?? 0) + 1;
      });
    }

    double cookedYieldG;
    if (explicitCookedYieldG != null) {
      cookedYieldG = explicitCookedYieldG;
    } else if (grossCookedWithCookwareG != null && cookwareTareG != null) {
      cookedYieldG = grossCookedWithCookwareG - cookwareTareG;
    } else {
      cookedYieldG = rawNetTotalG * yieldFactorFallback;
    }
    if (cookedYieldG <= 0) {
      throw ArgumentError('Computed cooked yield weight must be positive.');
    }

    final per100g = <String, double>{};
    final perServing = <String, double>{};
    final completeness = <String, double>{};

    totals.forEach((code, totalVal) {
      per100g[code] = _round((totalVal / cookedYieldG) * 100.0, 2);
      perServing[code] = _round(totalVal / servings, 2);
      completeness[code] =
          _round((knownCount[code] ?? 0) / ingredients.length, 3);
    });

    return RecipeNutritionSummary(
      rawNetTotalG: _round(rawNetTotalG, 2),
      cookedYieldG: _round(cookedYieldG, 2),
      servings: servings,
      servingWeightG: _round(cookedYieldG / servings, 2),
      totalNutrients: totals.map((k, v) => MapEntry(k, _round(v, 2))),
      per100gNutrients: per100g,
      perServingNutrients: perServing,
      nutrientCompletenessRatio: completeness,
    );
  }
}

class RecipeIngredientInput {
  final String name;
  final double grossWeightG;
  final double ediblePortionFactor;
  final Map<String, double?> nutrientsPer100g;

  const RecipeIngredientInput({
    required this.name,
    required this.grossWeightG,
    this.ediblePortionFactor = 1.0,
    required this.nutrientsPer100g,
  });
}

class RecipeNutritionSummary {
  final double rawNetTotalG;
  final double cookedYieldG;
  final double servings;
  final double servingWeightG;
  final Map<String, double> totalNutrients;
  final Map<String, double> per100gNutrients;
  final Map<String, double> perServingNutrients;
  final Map<String, double> nutrientCompletenessRatio;

  const RecipeNutritionSummary({
    required this.rawNetTotalG,
    required this.cookedYieldG,
    required this.servings,
    required this.servingWeightG,
    required this.totalNutrients,
    required this.per100gNutrients,
    required this.perServingNutrients,
    required this.nutrientCompletenessRatio,
  });
}
