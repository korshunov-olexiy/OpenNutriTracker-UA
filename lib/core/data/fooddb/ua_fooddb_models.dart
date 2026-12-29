import 'package:equatable/equatable.dart';
import 'package:opennutritracker/features/add_meal/domain/entity/meal_entity.dart';
import 'package:opennutritracker/features/add_meal/domain/entity/meal_nutriments_entity.dart';
import 'package:opennutritracker/features/add_meal/domain/entity/meal_portion_entity.dart';

/// Explicit trustworthiness status for a product or individual nutrient.
enum UAFoodTrustStatus {
  verifiedLabel('verified_label', 'Перевірено за етикеткою'),
  manufacturer('manufacturer', 'Отримано від виробника'),
  reference('reference', 'Довідникові дані'),
  calculated('calculated', 'Розраховано'),
  estimated('estimated', 'Приблизна оцінка'),
  needsReview('needs_review', 'Потребує перевірки'),
  conflicting('conflicting', 'Суперечливі дані'),
  noInfo('no_info', 'Немає інформації'),
  unverified('unverified', 'Неперевірений запис');

  final String code;
  final String labelUk;

  const UAFoodTrustStatus(this.code, this.labelUk);

  static UAFoodTrustStatus fromCode(String? code) {
    for (final s in values) {
      if (s.code == code) return s;
    }
    return UAFoodTrustStatus.unverified;
  }
}

class UAFoodPortion extends Equatable {
  final String labelUk;
  final String? labelEn;
  final String unitType;
  final double quantity;
  final double? gramWeight;
  final double? mlVolume;
  final bool isDefault;

  const UAFoodPortion({
    required this.labelUk,
    this.labelEn,
    required this.unitType,
    this.quantity = 1.0,
    this.gramWeight,
    this.mlVolume,
    this.isDefault = false,
  });

  MealPortionEntity? toMealPortionEntity() {
    final g = gramWeight;
    if (g == null || g <= 0) return null;
    return MealPortionEntity(
      label: labelUk,
      gramWeight: g,
      localized: true,
      englishLabel: labelEn,
    );
  }

  @override
  List<Object?> get props => [labelUk, unitType, quantity, gramWeight, mlVolume];
}

class UAFoodAdditiveInfo extends Equatable {
  final String code;
  final String nameUk;
  final String? functionalClass;
  final String efsaStatus;
  final String? whoAdi;
  final String? notesUk;
  final String? referenceUrl;

  const UAFoodAdditiveInfo({
    required this.code,
    required this.nameUk,
    this.functionalClass,
    required this.efsaStatus,
    this.whoAdi,
    this.notesUk,
    this.referenceUrl,
  });

  @override
  List<Object?> get props => [code, nameUk, efsaStatus];
}

class UAFoodAllergenInfo extends Equatable {
  final String code;
  final String nameUk;
  final String presenceType; // 'contains' | 'may_contain' | 'unknown'

  const UAFoodAllergenInfo({
    required this.code,
    required this.nameUk,
    required this.presenceType,
  });

  @override
  List<Object?> get props => [code, presenceType];
}

class UAFoodRecipeIngredient extends Equatable {
  final String ingredientNameUk;
  final double grossWeightG;
  final double ediblePortionFactor;
  final double netWeightG;
  final String state;

  const UAFoodRecipeIngredient({
    required this.ingredientNameUk,
    required this.grossWeightG,
    required this.ediblePortionFactor,
    required this.netWeightG,
    required this.state,
  });

  @override
  List<Object?> get props => [ingredientNameUk, netWeightG, state];
}

class UAFoodWeightedBarcodeRule extends Equatable {
  final String storeCode;
  final String storeNameUk;
  final String prefix;
  final int barcodeLength;
  final int pluStart;
  final int pluLength;
  final String valueType;
  final int valueStart;
  final int valueLength;
  final double valueDivisor;
  final bool enabled;

  const UAFoodWeightedBarcodeRule({
    required this.storeCode,
    required this.storeNameUk,
    required this.prefix,
    this.barcodeLength = 13,
    required this.pluStart,
    required this.pluLength,
    required this.valueType,
    required this.valueStart,
    required this.valueLength,
    this.valueDivisor = 1.0,
    this.enabled = true,
  });

  @override
  List<Object?> get props => [storeCode, prefix, enabled];
}

class UAFoodWeightedBarcodeMatch extends Equatable {
  final String storeCode;
  final String pluCode;
  final String valueType;
  final double value;
  final double? weightGrams;
  final double? priceUah;

  const UAFoodWeightedBarcodeMatch({
    required this.storeCode,
    required this.pluCode,
    required this.valueType,
    required this.value,
    this.weightGrams,
    this.priceUah,
  });

  @override
  List<Object?> get props => [storeCode, pluCode, valueType, value];
}

class UAFoodCatalogStats extends Equatable {
  final bool isOpen;
  final int totalProducts;
  final int packagedCount;
  final int basicCount;
  final int recipeCount;
  final int verifiedBarcodesCount;
  final Map<String, String> metadata;

  const UAFoodCatalogStats({
    required this.isOpen,
    required this.totalProducts,
    required this.packagedCount,
    required this.basicCount,
    required this.recipeCount,
    required this.verifiedBarcodesCount,
    required this.metadata,
  });

  String get catalogVersion => metadata['catalog_version'] ?? '—';
  String get schemaVersion => metadata['schema_version'] ?? '—';
  String get profile =>
      metadata['distribution_scope'] ?? metadata['profile'] ?? 'public';
  String get builtAt =>
      metadata['built_at_utc'] ?? metadata['built_at'] ?? '—';

  @override
  List<Object?> get props => [
        isOpen,
        totalProducts,
        packagedCount,
        basicCount,
        recipeCount,
        verifiedBarcodesCount,
        catalogVersion,
      ];
}

/// Complete product view read from local UAFoodDB SQLite catalog.
///
/// Missing nutrient values stay `null` (never coerced to `0.0`).
class UAFoodProduct extends Equatable {
  final int id;
  final String slug;
  final String productKind; // packaged | basic | recipe
  final String displayNameUk;
  final String? originalName;
  final String? brandName;
  final String? manufacturerName;
  final String? primaryBarcode;
  final String? countryOfOrigin;
  final double? netWeightG;
  final double? netVolumeMl;
  final double? densityGPerMl;
  final String defaultBasis; // per_100g | per_100ml | per_serving
  final String preparationState;
  final double? fatPercent;
  final UAFoodTrustStatus trustStatus;
  final int trustRank;
  final String? verifiedAt;
  final String? primarySourceName;
  final String? ingredientsText;

  // Nutrients per defaultBasis (NULL != 0)
  final double? energyKcal;
  final double? energyKj;
  final double? proteinsG;
  final double? fatG;
  final double? saturatedFatG;
  final double? monounsaturatedFatG;
  final double? polyunsaturatedFatG;
  final double? transFatG;
  final double? carbohydratesG;
  final double? sugarsG;
  final double? addedSugarsG;
  final double? fiberG;
  final double? saltG;
  final double? sodiumMg;
  final double? cholesterolMg;
  final double? calciumMg;
  final double? ironMg;
  final double? magnesiumMg;
  final double? phosphorusMg;
  final double? potassiumMg;
  final double? zincMg;
  final double? vitaminAUg;
  final double? vitaminCMg;
  final double? vitaminDUg;
  final double? vitaminB6Mg;
  final double? vitaminB12Ug;
  final double? niacinMg;

  final List<UAFoodPortion> portions;
  final List<UAFoodAllergenInfo> allergens;
  final List<UAFoodAdditiveInfo> additives;
  final List<UAFoodRecipeIngredient> recipeIngredients;

  const UAFoodProduct({
    required this.id,
    required this.slug,
    required this.productKind,
    required this.displayNameUk,
    this.originalName,
    this.brandName,
    this.manufacturerName,
    this.primaryBarcode,
    this.countryOfOrigin,
    this.netWeightG,
    this.netVolumeMl,
    this.densityGPerMl,
    this.defaultBasis = 'per_100g',
    this.preparationState = 'unknown',
    this.fatPercent,
    this.trustStatus = UAFoodTrustStatus.unverified,
    this.trustRank = 6,
    this.verifiedAt,
    this.primarySourceName,
    this.ingredientsText,
    this.energyKcal,
    this.energyKj,
    this.proteinsG,
    this.fatG,
    this.saturatedFatG,
    this.monounsaturatedFatG,
    this.polyunsaturatedFatG,
    this.transFatG,
    this.carbohydratesG,
    this.sugarsG,
    this.addedSugarsG,
    this.fiberG,
    this.saltG,
    this.sodiumMg,
    this.cholesterolMg,
    this.calciumMg,
    this.ironMg,
    this.magnesiumMg,
    this.phosphorusMg,
    this.potassiumMg,
    this.zincMg,
    this.vitaminAUg,
    this.vitaminCMg,
    this.vitaminDUg,
    this.vitaminB6Mg,
    this.vitaminB12Ug,
    this.niacinMg,
    this.portions = const [],
    this.allergens = const [],
    this.additives = const [],
    this.recipeIngredients = const [],
  });

  /// True only when allergen rows exist; absence of rows means "unknown", NEVER "allergen-free".
  bool get hasKnownAllergenDeclaration => allergens.isNotEmpty;

  /// Converts this UAFoodDB record into an OpenNutriTracker [MealEntity] without
  /// requiring a Hive schema migration (uses `MealSourceEntity.fdc` / `off` +
  /// `backendSource: 'uafooddb'` to preserve compatibility with upstream boxes).
  MealEntity toMealEntity() {
    final unit = defaultBasis == 'per_100ml' ? 'ml' : 'g';
    final defaultPortion = portions.where((p) => p.isDefault).firstOrNull ??
        portions.firstOrNull;
    final mealPortions = portions
        .map((p) => p.toMealPortionEntity())
        .nonNulls
        .toList(growable: false);

    return MealEntity(
      code: primaryBarcode ?? 'uadb:$slug',
      name: displayNameUk,
      brands: brandName,
      url: null,
      // Only suggest an entire package in the units printed on the nutrition panel.
      mealQuantity: (unit == 'ml' ? netVolumeMl : netWeightG)?.toString(),
      mealUnit: unit,
      servingQuantity: defaultPortion?.gramWeight ?? defaultPortion?.mlVolume,
      servingUnit: unit,
      servingSize: defaultPortion?.labelUk,
      servingSizeIsLocalized: defaultPortion != null,
      portions: mealPortions,
      nutriments: MealNutrimentsEntity(
        energyKcal100: energyKcal,
        carbohydrates100: carbohydratesG,
        fat100: fatG,
        proteins100: proteinsG,
        sugars100: sugarsG,
        saturatedFat100: saturatedFatG,
        fiber100: fiberG,
        monounsaturatedFat100: monounsaturatedFatG,
        polyunsaturatedFat100: polyunsaturatedFatG,
        transFat100: transFatG,
        cholesterol100: cholesterolMg,
        sodium100: sodiumMg,
        potassium100: potassiumMg,
        magnesium100: magnesiumMg,
        calcium100: calciumMg,
        iron100: ironMg,
        zinc100: zincMg,
        phosphorus100: phosphorusMg,
        vitaminA100: vitaminAUg,
        vitaminC100: vitaminCMg,
        vitaminD100: vitaminDUg,
        vitaminB6100: vitaminB6Mg,
        vitaminB12100: vitaminB12Ug,
        niacin100: niacinMg,
      ),
      source: primaryBarcode != null
          ? MealSourceEntity.off
          : MealSourceEntity.fdc,
      backendSource: 'uafooddb',
      detailed: true,
    );
  }

  @override
  List<Object?> get props => [id, slug, primaryBarcode, displayNameUk];
}
