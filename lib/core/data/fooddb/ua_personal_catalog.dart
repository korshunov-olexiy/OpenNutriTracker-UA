import 'dart:convert';
import 'dart:io';

import 'package:opennutritracker/core/data/fooddb/ua_fooddb_models.dart';
import 'package:opennutritracker/core/data/fooddb/ua_text_normalizer.dart';
import 'package:opennutritracker/features/scanner/util/barcode_check_digit.dart';

/// Separate, device-local snapshot. No SQL or remote URLs from the input run.
class UAPersonalCatalog {
  static const _stores = {
    'roshen': 'ROSHEN',
    'milkalliance': 'Молочний альянс',
    'silpo': 'Сільпо',
    'atb': 'АТБ',
    'fora': 'Фора',
    'auchan': 'Ашан',
    'varus': 'VARUS',
  };
  static const _maxBytes = 4 * 1024 * 1024;
  final _bySlug = <String, UAFoodProduct>{};
  final _byBarcode = <String, UAFoodProduct>{};
  final _searchText = <String, String>{};
  final _rows = <Map<String, dynamic>>[];
  int _skipped = 0;

  int get count => _bySlug.length;
  int get skipped => _skipped;
  UAFoodProduct? bySlug(String slug) => _bySlug[slug];
  UAFoodProduct? byBarcode(String code) => isValidBarcodeCheckDigit(code)
      ? _byBarcode[code.padLeft(14, '0')]
      : null;

  List<UAFoodProduct> search(String normalized) {
    final words = normalized.split(' ');
    return [
      for (final entry in _searchText.entries)
        if (words.every((word) => entry.value.contains(' $word')))
          _bySlug[entry.key]!,
    ];
  }

  static UAPersonalCatalog read(File file, Set<String> publicCodes) {
    if (file.lengthSync() > _maxBytes) {
      throw const FormatException('Розмір файлу перевищує 4 МіБ.');
    }
    final data = jsonDecode(file.readAsStringSync());
    if (data is! Map<String, dynamic> ||
        data['format'] != 'uafooddb.personal.v1' ||
        data['products'] is! List) {
      throw const FormatException('Виберіть файл UAFoodDB *.personal.json.');
    }
    final rows = data['products'] as List;
    if (rows.isEmpty || rows.length > 5000) {
      throw const FormatException('Допустимо від 1 до 5000 товарів.');
    }

    final result = UAPersonalCatalog();
    for (final row in rows) {
      if (row is! Map<String, dynamic>) throw const FormatException();
      final product = _product(row, -1 - result.count);
      final code = product.primaryBarcode?.padLeft(14, '0');
      if (result._bySlug.containsKey(product.slug) ||
          (code != null &&
              (publicCodes.contains(code) || result._byBarcode.containsKey(code)))) {
        result._skipped++;
        continue;
      }
      result._rows.add(row);
      result._bySlug[product.slug] = product;
      if (code != null) result._byBarcode[code] = product;
      final text = UATextNormalizer.normalizeQuery(
        '${product.displayNameUk} ${product.brandName ?? ''} ${product.primarySourceName}',
      );
      result._searchText[product.slug] = ' $text';
    }
    return result;
  }

  void save(File target) {
    if (count == 0) throw const FormatException('Немає нових товарів.');
    final bytes = utf8.encode(jsonEncode({
      'format': 'uafooddb.personal.v1',
      'products': _rows,
    }));
    if (bytes.length > _maxBytes) throw const FormatException();
    final temp = File('${target.path}.tmp');
    try {
      temp.writeAsBytesSync(bytes, flush: true);
      temp.renameSync(target.path);
    } finally {
      if (temp.existsSync()) temp.deleteSync();
    }
  }

  static UAFoodProduct _product(Map<String, dynamic> row, int id) {
    const invalid = FormatException('Перевірте товар і харчову цінність.');
    String text(String key, int limit) {
      final value = row[key];
      if (value is! String || value.trim().isEmpty || value.length > limit) {
        throw invalid;
      }
      return value.trim();
    }

    double number(String key, double max) {
      final value = row[key];
      if (value is! num || !value.isFinite || value < 0 || value > max) {
        throw invalid;
      }
      return value.toDouble();
    }

    final key = text('key', 96);
    final store = text('store', 32);
    final barcode = row['barcode'] == null ? null : text('barcode', 14);
    final basis = text('basis', 10);
    if (!_stores.containsKey(store) ||
        !key.startsWith('$store-') ||
        !RegExp(r'^[a-z0-9-]+$').hasMatch(key) ||
        (barcode != null &&
            (!isValidBarcodeCheckDigit(barcode) || int.parse(barcode) == 0)) ||
        (basis != 'per_100g' && basis != 'per_100ml')) {
      throw invalid;
    }
    final protein = number('proteins', 100);
    final fat = number('fat', 100);
    final carbs = number('carbohydrates', 100);
    if (protein + fat + carbs > 101.5) throw invalid;
    final salt = row['salt'] == null ? null : number('salt', 100);
    return UAFoodProduct(
      id: id,
      slug: 'private-$key',
      displayNameUk: text('name', 300),
      brandName: row['brand'] == null ? null : text('brand', 120),
      primarySourceName: _stores[store],
      productKind: 'packaged',
      primaryBarcode: barcode,
      defaultBasis: basis,
      netWeightG: row['grams'] == null ? null : number('grams', 100000),
      netVolumeMl: row['ml'] == null ? null : number('ml', 100000),
      energyKcal: number('energy_kcal', 950),
      proteinsG: protein,
      fatG: fat,
      carbohydratesG: carbs,
      sugarsG: row['sugars'] == null ? null : number('sugars', carbs + 1),
      saturatedFatG: row['saturated_fat'] == null
          ? null
          : number('saturated_fat', fat + 1),
      saltG: salt,
      sodiumMg: salt == null ? null : salt * 400,
    );
  }
}
