import 'dart:io';

import 'package:flutter/services.dart' show rootBundle;
import 'package:logging/logging.dart';
import 'package:opennutritracker/core/data/fooddb/ua_fooddb_models.dart';
import 'package:opennutritracker/core/data/fooddb/ua_personal_catalog.dart';
import 'package:opennutritracker/core/data/fooddb/ua_text_normalizer.dart';
import 'package:opennutritracker/features/scanner/util/barcode_check_digit.dart';
import 'package:path/path.dart' as p;
import 'package:path_provider/path_provider.dart';
import 'package:sqlite3/sqlite3.dart';

/// Read-only local SQLite 3 + FTS5 data source for UAFoodDB.
///
/// Strictly separated from Hive personal storage so catalog updates never
/// touch user diary entries, custom products, or settings.
class UAFoodDbDataSource {
  static const bundledAssetGzPath = 'assets/fooddb/uafooddb.sqlite.gz';
  static const dbFilename = 'uafooddb.sqlite';
  static const versionMarkerFilename = 'uafooddb.asset_version';
  static const currentBundledAssetVersion = '2026.12.28-r1';

  static final _log = Logger('UAFoodDbDataSource');

  Database? _db;
  String? _dbPath;

  UAPersonalCatalog _personal = UAPersonalCatalog();
  int get personalCount => _personal.count;
  int get reviewCount => _personal.pending;
  List<({String title, String source})> reviewPage(String query, int offset) =>
      _personal.reviewPage(query, offset);
  File get _personalFile =>
      File(p.join(p.dirname(_dbPath!), 'stores.personal.sqlite'));
  File get _oldPersonal =>
      File(p.join(p.dirname(_dbPath!), 'stores.personal.json'));

  Set<String> _publicCodes() {
    final db = _db;
    if (db == null) throw StateError('Catalog closed');
    return {
      for (final row in db.select(
        'SELECT barcode FROM product_barcodes WHERE checksum_valid = 1',
      ))
        (row['barcode'] as String).padLeft(14, '0'),
    };
  }

  UAPersonalCatalog previewPersonal(File file) =>
      UAPersonalCatalog.prepare(file, _publicCodes(), _personalFile.parent);

  Future<UAPersonalCatalog> previewPersonalAsync(File file) =>
      UAPersonalCatalog.prepareAsync(file, _publicCodes(), _personalFile.parent);

  UAPersonalCatalog? _installedPreview;
  void replacePersonal(UAPersonalCatalog catalog) {
    if (identical(_installedPreview, catalog)) return;
    final codes = _publicCodes();
    catalog.save(_personalFile);
    final next = UAPersonalCatalog.open(_personalFile, codes);
    _personal.close();
    _personal = next;
    _installedPreview = catalog;
    if (_oldPersonal.existsSync()) _oldPersonal.deleteSync();
  }

  void removePersonal() {
    if (_oldPersonal.existsSync()) _oldPersonal.deleteSync();
    if (_personalFile.existsSync()) _personalFile.deleteSync();
    _personal.close();
    _installedPreview = null;
    _personal = UAPersonalCatalog();
  }

  bool get isOpen => _db != null;
  String? get dbPath => _dbPath;

  /// Opens an existing SQLite catalog file directly (used by tests & updater).
  void openAtPath(String filePath) {
    close();
    final db = sqlite3.open(filePath, mode: OpenMode.readOnly);
    try {
      final integrity = db.select('PRAGMA integrity_check;').first.values.first;
      if (integrity != 'ok') {
        throw StateError('UAFoodDB integrity_check failed: $integrity');
      }
      _db = db;
      _dbPath = filePath;
      try {
        if (_personalFile.existsSync()) {
          _personal = UAPersonalCatalog.open(_personalFile, _publicCodes());
        } else if (_oldPersonal.existsSync()) {
          final legacy = previewPersonal(_oldPersonal);
          try {
            if (legacy.count > 0) replacePersonal(legacy);
          } finally {
            legacy.close();
          }
        }
      } on Object catch (error) {
        // A damaged personal file must not disable the public catalog.
        _log.warning('Personal catalog unavailable: ${error.runtimeType}');
      }
    } catch (_) {
      db.dispose();
      rethrow;
    }
  }

  /// Extracts the bundled compressed UAFoodDB asset on first launch (or newer
  /// bundled version) into app support storage and opens it read-only.
  ///
  /// Non-fatal if the asset is not present (e.g. minimal widget tests).
  Future<bool> initFromBundledAsset({String? customDirectoryPath}) async {
    try {
      final baseDir = customDirectoryPath != null
          ? Directory(customDirectoryPath)
          : Directory(
              p.join(
                (await getApplicationSupportDirectory()).path,
                'fooddb',
              ),
            );
      await baseDir.create(recursive: true);

      final dbFile = File(p.join(baseDir.path, dbFilename));
      final markerFile = File(p.join(baseDir.path, versionMarkerFilename));

      final existingVersion =
          markerFile.existsSync() ? markerFile.readAsStringSync().trim() : null;

      if (!dbFile.existsSync() ||
          existingVersion != currentBundledAssetVersion) {
        final byteData = await rootBundle.load(bundledAssetGzPath);
        final compressedBytes = byteData.buffer.asUint8List(
          byteData.offsetInBytes,
          byteData.lengthInBytes,
        );
        final rawBytes = gzip.decode(compressedBytes);

        final tmpFile = File('${dbFile.path}.tmp');
        await tmpFile.writeAsBytes(rawBytes, flush: true);

        // Verify before atomic swap
        final checkDb = sqlite3.open(tmpFile.path, mode: OpenMode.readOnly);
        try {
          final res =
              checkDb.select('PRAGMA integrity_check;').first.values.first;
          if (res != 'ok') {
            throw StateError('Bundled UAFoodDB failed integrity_check: $res');
          }
        } finally {
          checkDb.dispose();
        }

        await tmpFile.rename(dbFile.path);
        await markerFile.writeAsString(currentBundledAssetVersion, flush: true);
      }

      openAtPath(dbFile.path);
      return true;
    } catch (error, stack) {
      _log.warning('UAFoodDB bundled initialization skipped/failed', error, stack);
      return false;
    }
  }

  /// Safely swaps the active catalog handle after an external verified update.
  void reloadAtPath(String newPath) {
    openAtPath(newPath);
  }

  void close() {
    _db?.dispose();
    _db = null;
    _dbPath = null;
    _personal.close();
    _installedPreview = null;
    _personal = UAPersonalCatalog();
  }

  Map<String, String> getCatalogMetadata() {
    final db = _db;
    if (db == null) return const {};
    final rows = db.select('SELECT key, value FROM catalog_metadata');
    return {
      for (final row in rows) row['key'] as String: row['value'] as String,
    };
  }

  /// Runs SQLite PRAGMA integrity_check on the open catalog.
  bool checkIntegrity() {
    final db = _db;
    if (db == null) return false;
    final res = db.select('PRAGMA integrity_check;').first.values.first;
    return res == 'ok';
  }

  /// Queries real live counts from the active SQLite catalog (never hardcoded).
  UAFoodCatalogStats getCatalogStats() {
    final db = _db;
    if (db == null) {
      return const UAFoodCatalogStats(
        isOpen: false,
        totalProducts: 0,
        packagedCount: 0,
        basicCount: 0,
        recipeCount: 0,
        verifiedBarcodesCount: 0,
        metadata: {},
      );
    }
    int scalarInt(String sql) {
      final rows = db.select(sql);
      if (rows.isEmpty) return 0;
      return (rows.first.values.first as num?)?.toInt() ?? 0;
    }

    return UAFoodCatalogStats(
      isOpen: true,
      totalProducts: scalarInt('SELECT COUNT(*) FROM products'),
      packagedCount: scalarInt(
        "SELECT COUNT(*) FROM products WHERE product_kind = 'packaged'",
      ),
      basicCount: scalarInt(
        "SELECT COUNT(*) FROM products WHERE product_kind = 'basic'",
      ),
      recipeCount: scalarInt(
        "SELECT COUNT(*) FROM products WHERE product_kind = 'recipe'",
      ),
      verifiedBarcodesCount: scalarInt(
        'SELECT COUNT(*) FROM product_barcodes WHERE checksum_valid = 1',
      ),
      metadata: getCatalogMetadata(),
    );
  }

  /// Looks up a UAFoodDB product by its MealEntity code (`uadb:<slug>` or barcode).
  UAFoodProduct? findByCodeOrSlug(String? code) {
    final db = _db;
    if (db == null || code == null || code.trim().isEmpty) return null;
    final trimmed = code.trim();
    final personal = _personal.bySlug(
      trimmed.startsWith('uadb:') ? trimmed.substring(5) : trimmed,
    );
    if (personal != null) return personal;
    if (trimmed.startsWith('uadb:')) {
      final slug = trimmed.substring(5);
      final rows = db.select(
        'SELECT * FROM product_summary_v WHERE slug = ? LIMIT 1',
        [slug],
      );
      return rows.isEmpty ? null : _hydrateProduct(db, rows.first);
    }
    final byBarcode = findByBarcode(trimmed);
    if (byBarcode != null) return byBarcode;
    final bySlug = db.select(
      'SELECT * FROM product_summary_v WHERE slug = ? LIMIT 1',
      [trimmed],
    );
    return bySlug.isEmpty ? null : _hydrateProduct(db, bySlug.first);
  }

  /// Paginated Ukrainian FTS5 + barcode search without loading catalog into RAM.
  List<UAFoodProduct> searchByText(
    String rawQuery, {
    int limit = 25,
    int offset = 0,
    String? productKind,
  }) {
    final db = _db;
    if (db == null) return const [];
    final trimmed = rawQuery.trim();
    if (trimmed.isEmpty) return const [];

    // Direct barcode path if user typed/pasted an 8..14 digit GTIN
    final pureBarcode = UATextNormalizer.extractPureBarcode(trimmed);
    if (pureBarcode != null) {
      final matches = findAllByBarcode(pureBarcode);
      if (matches.isNotEmpty) return matches;
    }

    final norm = UATextNormalizer.normalizeQuery(trimmed);
    final ftsMatch = UATextNormalizer.toSafeFts5Match(trimmed, prefixLast: true);
    if (ftsMatch.isEmpty) return const [];

    final (page, publicOffset) = productKind == null || productKind == 'packaged'
        ? _personal.search(ftsMatch, limit, offset)
        : (<UAFoodProduct>[], offset);
    if (page.length == limit) return page;
    final kindClause = productKind != null ? 'AND v.product_kind = ?' : '';
    final params = <Object?>[
      ftsMatch,
      ?productKind,
      norm,
      norm,
      norm,
      limit - page.length,
      publicOffset,
    ];

    final rows = db.select(
      '''
      SELECT v.*,
             bm25(products_fts, 0.0, 12.0, 8.0, 7.0, 2.0, 2.0, 0.4, 15.0) AS rank_score
      FROM products_fts
      JOIN product_summary_v v ON v.id = products_fts.product_id
      WHERE products_fts MATCH ?
      $kindClause
      ORDER BY
        CASE
          WHEN products_fts.name_norm = ? THEN 0
          WHEN products_fts.name_norm LIKE ? || '%' THEN 1
          WHEN products_fts.name_norm LIKE '%' || ? || '%' THEN 2
          ELSE 3
        END,
        (rank_score - (v.ua_relevance_score * 0.25) + (v.trust_rank * 0.15)) ASC
      LIMIT ? OFFSET ?
      ''',
      params,
    );

    return [...page, for (final row in rows) _hydrateProduct(db, row)];
  }

  /// Instant indexed barcode lookup (target p95 <= 100ms, typically < 2ms).
  UAFoodProduct? findByBarcode(String rawBarcode) {
    final all = findAllByBarcode(rawBarcode);
    return all.isEmpty ? null : all.first;
  }

  /// Returns all matching product versions for a barcode (allows conflict/version selection).
  List<UAFoodProduct> findAllByBarcode(String rawBarcode) {
    final db = _db;
    if (db == null) return const [];
    final cleaned = rawBarcode.trim().replaceAll(RegExp(r'[\s\-]+'), '');
    if (cleaned.isEmpty) return const [];
    final personal = _personal.byBarcode(cleaned);
    if (personal != null) return [personal];

    final rows = db.select(
      '''
      SELECT v.*
      FROM product_barcodes pb
      JOIN product_summary_v v ON v.id = pb.product_id
      WHERE pb.barcode = ?
      ORDER BY v.trust_rank ASC, v.ua_relevance_score DESC
      LIMIT 10
      ''',
      [cleaned],
    );

    return rows.map((row) => _hydrateProduct(db, row)).toList(growable: false);
  }

  /// Browse curated Ukrainian dishes or basic foods paginated by kind.
  List<UAFoodProduct> listByKind(
    String productKind, {
    int limit = 50,
    int offset = 0,
  }) {
    final db = _db;
    if (db == null) return const [];
    final rows = db.select(
      '''
      SELECT v.*
      FROM product_summary_v v
      WHERE v.product_kind = ?
      ORDER BY v.ua_relevance_score DESC, v.display_name_uk ASC
      LIMIT ? OFFSET ?
      ''',
      [productKind, limit, offset],
    );
    return rows.map((row) => _hydrateProduct(db, row)).toList(growable: false);
  }

  /// Decodes a store-specific weighted barcode strictly from configured
  /// `weighted_barcode_rules` (never applies universal guesses).
  UAFoodWeightedBarcodeMatch? decodeWeightedBarcode(
    String rawBarcode, {
    required String storeCode,
  }) {
    final db = _db;
    if (db == null) return null;
    final cleaned = rawBarcode.trim().replaceAll(RegExp(r'[\s\-]+'), '');
    if (!isValidBarcodeCheckDigit(cleaned)) return null;

    final rows = db.select(
      '''
      SELECT * FROM weighted_barcode_rules
      WHERE store_code = ? AND enabled = 1 AND barcode_length = ?
      ''',
      [storeCode, cleaned.length],
    );

    for (final row in rows) {
      final prefix = row['prefix'] as String;
      if (!cleaned.startsWith(prefix)) continue;

      final pluStart = row['plu_start'] as int;
      final pluLen = row['plu_length'] as int;
      final valStart = row['value_start'] as int;
      final valLen = row['value_length'] as int;
      final divisor = (row['value_divisor'] as num).toDouble();
      final valueType = row['value_type'] as String;

      if (pluStart + pluLen > cleaned.length ||
          valStart + valLen > cleaned.length) {
        continue;
      }

      final pluCode = cleaned.substring(pluStart, pluStart + pluLen);
      final rawVal = int.tryParse(cleaned.substring(valStart, valStart + valLen));
      if (rawVal == null) continue;
      final val = divisor == 0 ? rawVal.toDouble() : rawVal / divisor;

      return UAFoodWeightedBarcodeMatch(
        storeCode: storeCode,
        pluCode: pluCode,
        valueType: valueType,
        value: val,
        weightGrams: valueType == 'weight_g'
            ? val
            : valueType == 'weight_kg_3dec'
                ? val * 1000.0
                : null,
        priceUah: valueType == 'price_kopiyka' ? val / 100.0 : null,
      );
    }
    return null;
  }

  UAFoodProduct _hydrateProduct(Database db, Row row) {
    final id = row['id'] as int;
    final basis = (row['default_basis'] as String?) ?? 'per_100g';

    // Load extended micronutrients for this product (keeps summary query fast)
    final nutRows = db.select(
      '''
      SELECT nutrient_code, value
      FROM product_nutrients
      WHERE product_id = ? AND basis = ? AND value IS NOT NULL
      ''',
      [id, basis],
    );
    final nuts = <String, double>{
      for (final nr in nutRows)
        nr['nutrient_code'] as String: (nr['value'] as num).toDouble(),
    };

    final portionRows = db.select(
      '''
      SELECT label_uk, label_en, unit_type, quantity, gram_weight, ml_volume, is_default
      FROM product_portions
      WHERE product_id = ?
      ORDER BY is_default DESC, id ASC
      ''',
      [id],
    );
    final portions = portionRows
        .map(
          (pr) => UAFoodPortion(
            labelUk: pr['label_uk'] as String,
            labelEn: pr['label_en'] as String?,
            unitType: pr['unit_type'] as String,
            quantity: (pr['quantity'] as num).toDouble(),
            gramWeight: (pr['gram_weight'] as num?)?.toDouble(),
            mlVolume: (pr['ml_volume'] as num?)?.toDouble(),
            isDefault: (pr['is_default'] as int) == 1,
          ),
        )
        .toList(growable: false);

    final allergenRows = db.select(
      '''
      SELECT a.code, a.name_uk, pa.presence_type
      FROM product_allergens pa
      JOIN allergens a ON a.code = pa.allergen_code
      WHERE pa.product_id = ?
      ''',
      [id],
    );
    final allergens = allergenRows
        .map(
          (ar) => UAFoodAllergenInfo(
            code: ar['code'] as String,
            nameUk: ar['name_uk'] as String,
            presenceType: ar['presence_type'] as String,
          ),
        )
        .toList(growable: false);

    final additiveRows = db.select(
      '''
      SELECT ad.code, ad.name_uk, ad.functional_class, ad.efsa_status,
             ad.who_adi, ad.notes_uk, ad.reference_url
      FROM product_additives pad
      JOIN additives ad ON ad.code = pad.additive_code
      WHERE pad.product_id = ?
      ''',
      [id],
    );
    final additives = additiveRows
        .map(
          (adr) => UAFoodAdditiveInfo(
            code: adr['code'] as String,
            nameUk: adr['name_uk'] as String,
            functionalClass: adr['functional_class'] as String?,
            efsaStatus: adr['efsa_status'] as String,
            whoAdi: adr['who_adi'] as String?,
            notesUk: adr['notes_uk'] as String?,
            referenceUrl: adr['reference_url'] as String?,
          ),
        )
        .toList(growable: false);

    final recipeRows = db.select(
      '''
      SELECT ri.ingredient_name_uk, ri.gross_weight_g, ri.edible_portion_factor,
             ri.net_weight_g, ri.state
      FROM recipes r
      JOIN recipe_ingredients ri ON ri.recipe_id = r.id
      WHERE r.product_id = ?
      ORDER BY ri.sort_order ASC
      ''',
      [id],
    );
    final recipeIngredients = recipeRows
        .map(
          (rr) => UAFoodRecipeIngredient(
            ingredientNameUk: rr['ingredient_name_uk'] as String,
            grossWeightG: (rr['gross_weight_g'] as num).toDouble(),
            ediblePortionFactor: (rr['edible_portion_factor'] as num).toDouble(),
            netWeightG: (rr['net_weight_g'] as num).toDouble(),
            state: rr['state'] as String,
          ),
        )
        .toList(growable: false);

    final sourceRow = db.select(
      '''
      SELECT ps.name
      FROM source_records sr
      JOIN product_sources ps ON ps.id = sr.source_id
      WHERE sr.product_id = ?
      ORDER BY ps.default_trust_rank ASC
      LIMIT 1
      ''',
      [id],
    );

    return UAFoodProduct(
      id: id,
      slug: row['slug'] as String,
      productKind: row['product_kind'] as String,
      displayNameUk: (row['display_name_uk'] as String?) ??
          (row['original_name'] as String?) ??
          (row['slug'] as String),
      originalName: row['original_name'] as String?,
      brandName: row['brand_name'] as String?,
      manufacturerName: row['manufacturer_name'] as String?,
      primaryBarcode: row['primary_barcode'] as String?,
      countryOfOrigin: row['country_of_origin'] as String?,
      netWeightG: (row['net_weight_g'] as num?)?.toDouble(),
      netVolumeMl: (row['net_volume_ml'] as num?)?.toDouble(),
      densityGPerMl: (row['density_g_per_ml'] as num?)?.toDouble(),
      defaultBasis: basis,
      preparationState: (row['preparation_state'] as String?) ?? 'unknown',
      fatPercent: (row['fat_percent'] as num?)?.toDouble(),
      trustStatus: UAFoodTrustStatus.fromCode(row['trust_status'] as String?),
      trustRank: (row['trust_rank'] as int?) ?? 6,
      verifiedAt: row['verified_at'] as String?,
      primarySourceName:
          sourceRow.isEmpty ? null : sourceRow.first['name'] as String?,
      ingredientsText: row['ingredients_text'] as String?,
      energyKcal: nuts['energy_kcal'],
      energyKj: nuts['energy_kj'],
      proteinsG: nuts['proteins'],
      fatG: nuts['fat'],
      saturatedFatG: nuts['saturated_fat'],
      monounsaturatedFatG: nuts['monounsaturated_fat'],
      polyunsaturatedFatG: nuts['polyunsaturated_fat'],
      transFatG: nuts['trans_fat'],
      carbohydratesG: nuts['carbohydrates'],
      sugarsG: nuts['sugars'],
      addedSugarsG: nuts['added_sugars'],
      fiberG: nuts['fiber'],
      saltG: nuts['salt'],
      sodiumMg: nuts['sodium'],
      cholesterolMg: nuts['cholesterol'],
      calciumMg: nuts['calcium'],
      ironMg: nuts['iron'],
      magnesiumMg: nuts['magnesium'],
      phosphorusMg: nuts['phosphorus'],
      potassiumMg: nuts['potassium'],
      zincMg: nuts['zinc'],
      vitaminAUg: nuts['vitamin_a'],
      vitaminCMg: nuts['vitamin_c'],
      vitaminDUg: nuts['vitamin_d'],
      vitaminB6Mg: nuts['vitamin_b6'],
      vitaminB12Ug: nuts['vitamin_b12'],
      niacinMg: nuts['niacin'],
      portions: portions,
      allergens: allergens,
      additives: additives,
      recipeIngredients: recipeIngredients,
    );
  }
}
