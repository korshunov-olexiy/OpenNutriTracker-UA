import 'dart:convert';
import 'dart:io';
import 'dart:isolate';

import 'package:path/path.dart' as p;
import 'package:sqlite3/sqlite3.dart';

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
  static const _maxBytes = 24 * 1024 * 1024;
  static const _maxRows = 50000;
  Database? _db;
  Directory? _work;
  int count = 0;
  int skipped = 0;
  int pending = 0;

  static Future<UAPersonalCatalog> prepareAsync(
    File file,
    Set<String> codes,
    Directory directory,
  ) => Isolate.run(() => prepare(file, codes, directory));

  // The user supplies JSON only. SQL, schema, and temporary paths are local.
  static UAPersonalCatalog prepare(
    File file,
    Set<String> publicCodes,
    Directory directory,
  ) {
    if (file.lengthSync() > _maxBytes) {
      throw const FormatException('Розмір файлу перевищує 24 МіБ.');
    }
    final data = jsonDecode(file.readAsStringSync());
    if (data is! Map<String, dynamic> ||
        data['format'] != 'uafooddb.personal.v1' ||
        data['products'] is! List) {
      throw const FormatException('Виберіть файл UAFoodDB *.personal.json.');
    }
    final rows = data['products'] as List;
    final review = data['review'] ?? const [];
    if (rows.isEmpty ||
        rows.length > _maxRows ||
        review is! List ||
        review.length > _maxRows) {
      throw const FormatException(
        'Допустимо від 1 до 50 000 товарів і до 50 000 назв для перевірки.',
      );
    }
    final result = UAPersonalCatalog();
    final tmp = directory.createTempSync('store-import-');
    result._work = tmp;
    try {
      final db = sqlite3.open(p.join(tmp.path, 'catalog.db'));
      try {
        db.execute('''
          PRAGMA user_version=1;
          CREATE TABLE items(id INTEGER PRIMARY KEY, slug TEXT UNIQUE, code TEXT UNIQUE, body TEXT NOT NULL);
          CREATE VIRTUAL TABLE names USING fts5(words, tokenize='unicode61 remove_diacritics 0');
          CREATE TABLE review(id INTEGER PRIMARY KEY, item_key TEXT UNIQUE, title TEXT, brand TEXT);
          CREATE VIRTUAL TABLE review_fts USING fts5(words, tokenize='unicode61 remove_diacritics 0');
          BEGIN;
        ''');
        final insert = db.prepare('INSERT INTO items VALUES(?,?,?,?)');
        final index = db.prepare('INSERT INTO names(rowid,words) VALUES(?,?)');
        final note = db.prepare('INSERT INTO review VALUES(?,?,?,?)');
        final noteIndex = db.prepare(
          'INSERT INTO review_fts(rowid,words) VALUES(?,?)',
        );
        final slugs = <String>{};
        final barcodes = <String>{...publicCodes};
        try {
          for (final row in rows) {
            if (row is! Map<String, dynamic>) throw const FormatException();
            final product = _product(row, -1 - result.count);
            final code = product.primaryBarcode?.padLeft(14, '0');
            if (slugs.contains(product.slug) ||
                (code != null && barcodes.contains(code))) {
              result.skipped++;
              continue;
            }
            slugs.add(product.slug);
            if (code != null) barcodes.add(code);
            final id = ++result.count;
            insert.execute([id, product.slug, code, jsonEncode(row)]);
            index.execute([
              id,
              UATextNormalizer.normalizeQuery(
                '${product.displayNameUk} ${product.brandName ?? ''} ${product.primarySourceName}',
              ),
            ]);
          }
          for (final row in review) {
            if (row is! Map<String, dynamic>) throw const FormatException();
            final key = row['key'];
            final title = row['name'];
            final brand = row['brand'] ?? '';
            if (key is! String ||
                !RegExp(r'^(atb|silpo)-[0-9]{1,16}$').hasMatch(key) ||
                title is! String ||
                title.trim().isEmpty ||
                title.length > 300 ||
                brand is! String ||
                brand.length > 120 ||
                !slugs.add('private-$key')) {
              throw const FormatException('Перевірте довідник назв.');
            }
            final id = ++result.pending;
            final store = _stores[key.split('-').first];
            note.execute([id, key, title, brand]);
            noteIndex.execute([
              id,
              UATextNormalizer.normalizeQuery('$title $brand $store'),
            ]);
          }
          db.execute('COMMIT');
        } finally {
          insert.dispose();
          index.dispose();
          note.dispose();
          noteIndex.dispose();
        }
        if (db.select('PRAGMA quick_check').first.values.first != 'ok') {
          throw const FormatException('Не вдалося перевірити індекс.');
        }
      } finally {
        db.dispose();
      }
      return result;
    } catch (_) {
      result.close();
      rethrow;
    }
  }

  static UAPersonalCatalog open(File file, Set<String> publicCodes) {
    final result = UAPersonalCatalog();
    final db = sqlite3.open(file.path, mode: OpenMode.readOnly);
    result._db = db;
    try {
      if (db.select('PRAGMA user_version').first.values.first != 1) {
        throw const FormatException();
      }
      // Public updates can add barcodes after the original personal import.
      db.execute('CREATE TEMP TABLE hidden(id INTEGER PRIMARY KEY)');
      final hide = db.prepare('INSERT INTO hidden VALUES(?)');
      try {
        for (final row in db.select(
          'SELECT id,code FROM items WHERE code IS NOT NULL',
        )) {
          if (publicCodes.contains(row['code'])) {
            hide.execute([row['id']]);
            result.skipped++;
          }
        }
      } finally {
        hide.dispose();
      }
      result.count =
          (db.select('SELECT count(*) FROM items').first.values.first as int) -
          result.skipped;
      result.pending =
          db.select('SELECT count(*) FROM review').first.values.first as int;
      return result;
    } catch (_) {
      result.close();
      rethrow;
    }
  }

  void save(File target) {
    final work = _work;
    if (work == null || count == 0) {
      throw const FormatException('Немає нових товарів.');
    }
    File(p.join(work.path, 'catalog.db')).renameSync(target.path);
    close();
  }

  void close() {
    _db?.dispose();
    _db = null;
    final tmp = _work;
    _work = null;
    if (tmp != null && tmp.existsSync()) tmp.deleteSync(recursive: true);
  }

  static UAFoodProduct _decode(Row row) => _product(
    jsonDecode(row['body'] as String) as Map<String, dynamic>,
    -(row['id'] as int),
  );

  UAFoodProduct? _lookup(String column, String value) {
    final db = _db;
    if (db == null) return null;
    final rows = db.select(
      'SELECT id,body FROM items WHERE $column=? AND id NOT IN hidden',
      [value],
    );
    return rows.isEmpty ? null : _decode(rows.first);
  }

  UAFoodProduct? bySlug(String slug) => _lookup('slug', slug);
  UAFoodProduct? byBarcode(String code) => isValidBarcodeCheckDigit(code)
      ? _lookup('code', code.padLeft(14, '0'))
      : null;

  // Fetch only the displayed page. Count only after an overshoot.
  (List<UAFoodProduct>, int) search(String match, int limit, int offset) {
    final db = _db;
    if (db == null || count == 0) return (<UAFoodProduct>[], offset);
    const from =
        'FROM names JOIN items ON items.id=names.rowid '
        'WHERE names MATCH ? AND items.id NOT IN hidden';
    final page = db
        .select(
          'SELECT items.id,body $from ORDER BY names.rowid LIMIT ? OFFSET ?',
          [match, limit, offset],
        )
        .map(_decode)
        .toList();
    if (page.isNotEmpty || offset == 0) return (page, 0);
    final n =
        db.select('SELECT count(*) $from', [match]).first.values.first as int;
    return (page, offset - n);
  }

  List<({String title, String source})> reviewPage(String query, int offset) {
    final db = _db;
    if (db == null || pending == 0) return [];
    final match = UATextNormalizer.toSafeFts5Match(query);
    final rows = match.isEmpty
        ? db.select('SELECT * FROM review ORDER BY id LIMIT 50 OFFSET ?', [
            offset,
          ])
        : db.select(
            'SELECT review.* FROM review_fts JOIN review ON review.id=review_fts.rowid '
            'WHERE review_fts MATCH ? ORDER BY review_fts.rowid LIMIT 50 OFFSET ?',
            [match, offset],
          );
    return [
      for (final r in rows)
        (
          title: r['title'] as String,
          source: [
            _stores[(r['item_key'] as String).split('-').first]!,
            (r['item_key'] as String).split('-').last,
            if ((r['brand'] as String).isNotEmpty) r['brand'] as String,
          ].join(' · '),
        ),
    ];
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
