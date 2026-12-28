import 'dart:convert';
import 'dart:io';

import 'package:crypto/crypto.dart';
import 'package:cryptography/cryptography.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:opennutritracker/core/data/fooddb/ua_catalog_updater.dart';
import 'package:opennutritracker/core/data/fooddb/ua_fooddb_data_source.dart';
import 'package:opennutritracker/core/data/fooddb/ua_text_normalizer.dart';
import 'package:path/path.dart' as p;
import 'package:sqlite3/sqlite3.dart';

/// Creates a minimal valid UAFoodDB SQLite catalog using the exact canonical schema.
void _createTestCatalogDb(String dbPath) {
  final db = sqlite3.open(dbPath);
  try {
    db.execute('PRAGMA user_version = 1;');
    db.execute('''
      CREATE TABLE catalog_metadata (key TEXT PRIMARY KEY, value TEXT NOT NULL);
      CREATE TABLE source_licenses (code TEXT PRIMARY KEY, name TEXT NOT NULL, spdx_id TEXT, url TEXT, redistribution_allowed INTEGER NOT NULL, attribution_text TEXT NOT NULL);
      CREATE TABLE product_sources (id INTEGER PRIMARY KEY AUTOINCREMENT, code TEXT NOT NULL UNIQUE, name TEXT NOT NULL, homepage_url TEXT, license_code TEXT NOT NULL, distribution_scope TEXT NOT NULL, default_trust_rank INTEGER NOT NULL, notes TEXT);
      CREATE TABLE brands (id INTEGER PRIMARY KEY AUTOINCREMENT, canonical_name TEXT NOT NULL UNIQUE, normalized_name TEXT NOT NULL, country_code TEXT);
      CREATE TABLE manufacturers (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL UNIQUE, normalized_name TEXT NOT NULL, country_code TEXT);
      CREATE TABLE products (
        id INTEGER PRIMARY KEY AUTOINCREMENT, slug TEXT NOT NULL UNIQUE, product_kind TEXT NOT NULL,
        brand_id INTEGER, manufacturer_id INTEGER, country_of_origin TEXT, countries_sold_json TEXT NOT NULL DEFAULT '[]',
        net_weight_g REAL, net_volume_ml REAL, density_g_per_ml REAL, default_basis TEXT NOT NULL DEFAULT 'per_100g',
        preparation_state TEXT NOT NULL DEFAULT 'unknown', fat_percent REAL, trust_status TEXT NOT NULL DEFAULT 'reference',
        trust_rank INTEGER NOT NULL DEFAULT 5, ua_relevance_score REAL NOT NULL DEFAULT 10.0, verified_at TEXT,
        is_active INTEGER NOT NULL DEFAULT 1, current_version_id INTEGER
      );
      CREATE TABLE product_barcodes (id INTEGER PRIMARY KEY AUTOINCREMENT, product_id INTEGER NOT NULL, barcode TEXT NOT NULL, barcode_type TEXT NOT NULL, checksum_valid INTEGER NOT NULL, is_primary INTEGER NOT NULL DEFAULT 0, source_id INTEGER NOT NULL);
      CREATE TABLE product_names (id INTEGER PRIMARY KEY AUTOINCREMENT, product_id INTEGER NOT NULL, lang TEXT NOT NULL, name TEXT NOT NULL, normalized_name TEXT NOT NULL, is_primary INTEGER NOT NULL DEFAULT 0);
      CREATE TABLE product_nutrients (id INTEGER PRIMARY KEY AUTOINCREMENT, product_id INTEGER NOT NULL, version_id INTEGER, nutrient_code TEXT NOT NULL, basis TEXT NOT NULL, value REAL, unit TEXT NOT NULL, data_status TEXT NOT NULL, source_id INTEGER NOT NULL, verified_at TEXT);
      CREATE TABLE product_ingredients (id INTEGER PRIMARY KEY AUTOINCREMENT, product_id INTEGER NOT NULL, version_id INTEGER, lang TEXT NOT NULL, ingredients_text TEXT NOT NULL);
      CREATE TABLE allergens (code TEXT PRIMARY KEY, name_uk TEXT NOT NULL, name_en TEXT NOT NULL);
      CREATE TABLE product_allergens (product_id INTEGER NOT NULL, allergen_code TEXT NOT NULL, presence_type TEXT NOT NULL, source_id INTEGER NOT NULL);
      CREATE TABLE additives (code TEXT PRIMARY KEY, name_uk TEXT NOT NULL, name_en TEXT NOT NULL, functional_class TEXT, efsa_status TEXT NOT NULL, who_adi TEXT, notes_uk TEXT, reference_url TEXT);
      CREATE TABLE product_additives (product_id INTEGER NOT NULL, additive_code TEXT NOT NULL, source_id INTEGER NOT NULL);
      CREATE TABLE source_records (id INTEGER PRIMARY KEY AUTOINCREMENT, product_id INTEGER NOT NULL, source_id INTEGER NOT NULL, external_id TEXT NOT NULL, source_url TEXT, fetched_at TEXT NOT NULL);
      CREATE TABLE product_portions (id INTEGER PRIMARY KEY AUTOINCREMENT, product_id INTEGER NOT NULL, label_uk TEXT NOT NULL, label_en TEXT, unit_type TEXT NOT NULL, quantity REAL NOT NULL, gram_weight REAL, ml_volume REAL, is_default INTEGER NOT NULL DEFAULT 0, source_id INTEGER NOT NULL);
      CREATE TABLE recipes (id INTEGER PRIMARY KEY AUTOINCREMENT, product_id INTEGER NOT NULL UNIQUE, dish_category TEXT NOT NULL, default_servings REAL NOT NULL, raw_total_weight_g REAL NOT NULL, cooked_yield_weight_g REAL NOT NULL, yield_factor REAL NOT NULL, cookware_tare_g REAL, notes_uk TEXT);
      CREATE TABLE recipe_ingredients (id INTEGER PRIMARY KEY AUTOINCREMENT, recipe_id INTEGER NOT NULL, ingredient_product_id INTEGER, ingredient_name_uk TEXT NOT NULL, gross_weight_g REAL NOT NULL, edible_portion_factor REAL NOT NULL, net_weight_g REAL NOT NULL, state TEXT NOT NULL, sort_order INTEGER NOT NULL DEFAULT 0);
      CREATE TABLE weighted_barcode_rules (id INTEGER PRIMARY KEY AUTOINCREMENT, store_code TEXT NOT NULL, store_name_uk TEXT NOT NULL, prefix TEXT NOT NULL, barcode_length INTEGER NOT NULL DEFAULT 13, plu_start INTEGER NOT NULL, plu_length INTEGER NOT NULL, value_type TEXT NOT NULL, value_start INTEGER NOT NULL, value_length INTEGER NOT NULL, value_divisor REAL NOT NULL DEFAULT 1.0, enabled INTEGER NOT NULL DEFAULT 1, notes_uk TEXT);
      CREATE VIRTUAL TABLE products_fts USING fts5(product_id UNINDEXED, name_norm, aliases_norm, brand_norm, manufacturer_norm, category_norm, ingredients_norm, barcodes_norm, tokenize='unicode61 remove_diacritics 0');
      CREATE VIEW product_summary_v AS
      SELECT p.id, p.slug, p.product_kind,
        (SELECT pn.name FROM product_names pn WHERE pn.product_id = p.id AND pn.lang = 'uk' LIMIT 1) AS display_name_uk,
        NULL AS original_name,
        b.canonical_name AS brand_name,
        NULL AS manufacturer_name,
        (SELECT pb.barcode FROM product_barcodes pb WHERE pb.product_id = p.id LIMIT 1) AS primary_barcode,
        p.country_of_origin, p.net_weight_g, p.net_volume_ml, p.density_g_per_ml,
        p.default_basis, p.preparation_state, p.fat_percent, p.trust_status,
        p.trust_rank, p.ua_relevance_score, p.verified_at,
        (SELECT pi.ingredients_text FROM product_ingredients pi WHERE pi.product_id = p.id LIMIT 1) AS ingredients_text
      FROM products p LEFT JOIN brands b ON b.id = p.brand_id WHERE p.is_active = 1;
    ''');

    db.execute("INSERT INTO catalog_metadata VALUES ('catalog_version', '2026.12.27'), ('distribution_scope', 'public');");
    db.execute("INSERT INTO source_licenses VALUES ('ODbL-1.0', 'ODbL 1.0', 'ODbL-1.0', 'https://opendatacommons.org', 1, 'OFF');");
    db.execute("INSERT INTO product_sources (id, code, name, license_code, distribution_scope, default_trust_rank) VALUES (1, 'openfoodfacts', 'Open Food Facts', 'ODbL-1.0', 'public', 3);");
    db.execute("INSERT INTO brands (id, canonical_name, normalized_name) VALUES (1, 'Яготинське', 'яготинське');");
    db.execute("INSERT INTO products (id, slug, product_kind, brand_id, net_weight_g, fat_percent, trust_status, trust_rank, ua_relevance_score, verified_at) VALUES (1, 'milk-yahotynske-2-6', 'packaged', 1, 900.0, 2.6, 'verified_label', 1, 12.0, '2026-12-27');");
    db.execute("INSERT INTO product_names (product_id, lang, name, normalized_name, is_primary) VALUES (1, 'uk', 'Молоко Яготинське 2,6%', 'молоко яготинське 2.6', 1);");
    db.execute("INSERT INTO product_barcodes (product_id, barcode, barcode_type, checksum_valid, is_primary, source_id) VALUES (1, '4820024700016', 'EAN-13', 1, 1, 1);");
    db.execute("INSERT INTO product_nutrients (product_id, nutrient_code, basis, value, unit, data_status, source_id) VALUES (1, 'energy_kcal', 'per_100g', 53.0, 'kcal', 'verified_label', 1), (1, 'proteins', 'per_100g', 2.8, 'g', 'verified_label', 1), (1, 'fat', 'per_100g', 2.6, 'g', 'verified_label', 1), (1, 'carbohydrates', 'per_100g', 4.7, 'g', 'verified_label', 1);");
    db.execute("INSERT INTO source_records (product_id, source_id, external_id, fetched_at) VALUES (1, 1, '4820024700016', '2026-12-27');");
    db.execute("INSERT INTO products_fts VALUES (1, 'молоко яготинське 2.6', 'яготин молоко', 'яготинське', '', 'молочні продукти', 'молоко коров''яче', '4820024700016');");
    db.execute("INSERT INTO weighted_barcode_rules (store_code, store_name_uk, prefix, barcode_length, plu_start, plu_length, value_type, value_start, value_length, value_divisor, enabled) VALUES ('silpo', 'Сільпо', '22', 13, 2, 5, 'weight_g', 7, 5, 1.0, 1);");
  } finally {
    db.dispose();
  }
}

void main() {
  group('UATextNormalizer & FTS5 security', () {
    test('normalizes Ukrainian apostrophes and decimal commas identically', () {
      expect(UATextNormalizer.normalizeQuery("м'ясо"), UATextNormalizer.normalizeQuery('м’ясо'));
      expect(UATextNormalizer.normalizeQuery('яготинське 2,6%'), UATextNormalizer.normalizeQuery('яготинське 2.6'));
    });

    test('sanitizes SQL injection and FTS5 syntax payloads safely', () {
      final q = UATextNormalizer.toSafeFts5Match("'; DROP TABLE products; --");
      expect(q.contains(';'), isFalse);
      expect(q.contains('DROP TABLE'), isFalse);
    });
  });

  group('UAFoodDbDataSource SQLite + FTS5', () {
    late Directory tmpDir;
    late UAFoodDbDataSource dataSource;

    setUp(() {
      tmpDir = Directory.systemTemp.createTempSync('uafooddb_test_');
      final dbPath = p.join(tmpDir.path, 'uafooddb.sqlite');
      _createTestCatalogDb(dbPath);
      dataSource = UAFoodDbDataSource()..openAtPath(dbPath);
    });

    tearDown(() {
      dataSource.close();
      tmpDir.deleteSync(recursive: true);
    });

    test('personal snapshot is isolated, searchable and replaceable', () {
      final file = File(p.join(tmpDir.path, 'import.json'));
      final item = {
        'key': 'roshen-123',
        'store': 'roshen',
        'name': 'Тестові вафлі',
        'barcode': '4823077614675',
        'basis': 'per_100g',
        'energy_kcal': 420,
        'proteins': 5,
        'fat': 20,
        'carbohydrates': 55,
      };
      file.writeAsStringSync(jsonEncode({
        'format': 'uafooddb.personal.v1',
        'products': [
          item,
          item,
          {...item, 'key': 'roshen-124', 'barcode': '4820024700016'},
          {...item, 'key': 'silpo-123', 'store': 'silpo', 'barcode': null},
        ],
      }));
      final preview = dataSource.previewPersonal(file);
      expect(preview.count, 2);
      expect(preview.skipped, 2);
      expect(dataSource.personalCount, 0);
      dataSource.replacePersonal(preview);
      dataSource.replacePersonal(preview);
      dataSource.openAtPath(p.join(tmpDir.path, 'uafooddb.sqlite'));
      expect(dataSource.personalCount, 2);
      expect(dataSource.getCatalogStats().totalProducts, 1);
      expect(dataSource.findByBarcode('4823077614675')?.energyKcal, 420);
      expect(dataSource.findByBarcode('4820024700016')?.id, 1);
      expect(dataSource.findByCodeOrSlug('uadb:private-silpo-123'), isNotNull);
      expect(dataSource.searchByText('вафл', limit: 1, offset: 1).single.slug,
          'private-silpo-123');
      expect(dataSource.searchByText('вафл', productKind: 'recipe'), isEmpty);
      for (final bad in [
        {...item, 'fat': -1},
        {...item, 'barcode': '4823077614676'},
        {...item, 'proteins': null},
      ]) {
        file.writeAsStringSync(jsonEncode({
          'format': 'uafooddb.personal.v1',
          'products': [item, bad],
        }));
        expect(() => dataSource.previewPersonal(file), throwsFormatException);
        expect(dataSource.personalCount, 2);
      }
      dataSource.removePersonal();
      dataSource.openAtPath(p.join(tmpDir.path, 'uafooddb.sqlite'));
      expect(dataSource.personalCount, 0);
      expect(dataSource.findByBarcode('4823077614675'), isNull);
    });

    test('finds Ukrainian products via FTS5 with decimal comma/dot and synonyms', () {
      final hitsComma = dataSource.searchByText('яготинське 2,6%');
      final hitsDot = dataSource.searchByText('яготинське 2.6');
      final hitsSyn = dataSource.searchByText('молоко яготин');

      expect(hitsComma, isNotEmpty);
      expect(hitsComma.first.slug, 'milk-yahotynske-2-6');
      expect(hitsDot.first.slug, 'milk-yahotynske-2-6');
      expect(hitsSyn.first.slug, 'milk-yahotynske-2-6');

      final meal = hitsComma.first.toMealEntity();
      expect(meal.nutriments.energyKcal100, 53.0);
      expect(meal.nutriments.proteins100, 2.8);
      // Unknown iron stays null, never 0.0
      expect(meal.nutriments.iron100, isNull);
    });

    test('resolves barcodes offline and decodes store-specific weighted barcodes', () {
      final found = dataSource.findByBarcode('4820024700016');
      expect(found, isNotNull);
      expect(found!.brandName, 'Яготинське');

      // Weighted barcode for Silpo: prefix 22 + PLU 12345 + 00450g + check digit 8
      final weighted = dataSource.decodeWeightedBarcode('2212345004508', storeCode: 'silpo');
      expect(weighted, isNotNull);
      expect(weighted!.pluCode, '12345');
      expect(weighted.weightGrams, 450.0);
      // Different store rule does not match
      expect(dataSource.decodeWeightedBarcode('2212345004508', storeCode: 'atb'), isNull);

      final stats = dataSource.getCatalogStats();
      expect(stats.isOpen, isTrue);
      expect(stats.totalProducts, 1);
      expect(stats.verifiedBarcodesCount, 1);
      expect(dataSource.checkIntegrity(), isTrue);
      expect(dataSource.findByCodeOrSlug('uadb:milk-yahotynske-2-6')?.id, 1);
      expect(dataSource.findByCodeOrSlug('4820024700016')?.id, 1);
    });
  });

  group('Bundled real UAFoodDB asset smoke test', () {
    test('decompresses and queries real bundled Ukrainian catalog offline', () {
      final gzFile = File('assets/fooddb/uafooddb.sqlite.gz');
      expect(gzFile.existsSync(), isTrue);

      final tmpDir = Directory.systemTemp.createTempSync('uafooddb_real_');
      final dbPath = p.join(tmpDir.path, 'uafooddb.sqlite');
      try {
        final rawBytes = gzip.decode(gzFile.readAsBytesSync());
        File(dbPath).writeAsBytesSync(rawBytes, flush: true);

        final ds = UAFoodDbDataSource()..openAtPath(dbPath);
        try {
          expect(ds.checkIntegrity(), isTrue);
          final stats = ds.getCatalogStats();
          expect(stats.totalProducts, greaterThanOrEqualTo(7000));
          expect(stats.verifiedBarcodesCount, greaterThanOrEqualTo(6800));
          expect(stats.recipeCount, greaterThanOrEqualTo(30));

          final cookies = ds.findByBarcode('4823077614675');
          expect(cookies?.slug, 'off-4823077614675');
          final beans = ds.searchByText('квасоля чилі', limit: 5);
          expect(beans.map((item) => item.slug), contains('off-3083680090742'));

          final yahotyn = ds.searchByText('молоко яготин');
          expect(yahotyn, isNotEmpty);
          final oleina = ds.searchByText('олія олейна');
          expect(oleina, isNotEmpty);
          final borshch = ds.searchByText('борщ');
          expect(borshch, isNotEmpty);
        } finally {
          ds.close();
        }
      } finally {
        tmpDir.deleteSync(recursive: true);
      }
    });
  });

  group('UACatalogUpdater Ed25519 signature & rollback', () {
    test('accepts valid Ed25519 signed catalog and rejects tampered/unsigned updates', () async {
      final tmpDir = Directory.systemTemp.createTempSync('uafooddb_upd_');
      try {
        final newDbPath = p.join(tmpDir.path, 'src.sqlite');
        _createTestCatalogDb(newDbPath);
        final rawBytes = File(newDbPath).readAsBytesSync();
        final gzBytes = gzip.encode(rawBytes);

        final ed = Ed25519();
        final keyPair = await ed.newKeyPair();
        final pubKey = await keyPair.extractPublicKey();

        final unsignedManifest = UAFoodCatalogManifest(
          schemaVersion: '1.0.0',
          catalogVersion: '2026.12.28',
          distributionScope: 'public',
          minCompatibleAppVersion: '2.7.0',
          recordCount: 1,
          sqliteSizeBytes: rawBytes.length,
          sqliteSha256: sha256.convert(rawBytes).toString(),
          compressedSha256: sha256.convert(gzBytes).toString(),
          signatureBase64: null,
        );

        final updater = UACatalogUpdater(trustedPublicKeyBytes: pubKey.bytes);
        final installedPath = p.join(tmpDir.path, 'installed', 'uafooddb.sqlite');

        // Unsigned catalog MUST be rejected even with matching SHA-256
        await expectLater(
          updater.installSignedUpdate(
            manifest: unsignedManifest,
            compressedBytes: gzBytes,
            targetDbPath: installedPath,
          ),
          throwsA(isA<CatalogUpdateException>()),
        );

        // Properly signed catalog installs cleanly
        final sig = await ed.sign(
          unsignedManifest.canonicalSigningPayload(),
          keyPair: keyPair,
        );
        final signedManifest = UAFoodCatalogManifest(
          schemaVersion: unsignedManifest.schemaVersion,
          catalogVersion: unsignedManifest.catalogVersion,
          distributionScope: unsignedManifest.distributionScope,
          minCompatibleAppVersion: unsignedManifest.minCompatibleAppVersion,
          recordCount: unsignedManifest.recordCount,
          sqliteSizeBytes: unsignedManifest.sqliteSizeBytes,
          sqliteSha256: unsignedManifest.sqliteSha256,
          compressedSha256: unsignedManifest.compressedSha256,
          signatureBase64: base64Encode(sig.bytes),
        );

        final ds = UAFoodDbDataSource();
        await updater.installSignedUpdate(
          manifest: signedManifest,
          compressedBytes: gzBytes,
          targetDbPath: installedPath,
          liveDataSource: ds,
        );
        expect(ds.isOpen, isTrue);
        expect(ds.findByBarcode('4820024700016'), isNotNull);
        ds.close();
      } finally {
        tmpDir.deleteSync(recursive: true);
      }
    });
  });
}
