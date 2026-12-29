import 'dart:convert';
import 'dart:io';

import 'package:flutter_test/flutter_test.dart';
import 'package:opennutritracker/core/data/fooddb/ua_fooddb_data_source.dart';
import 'package:opennutritracker/features/settings/presentation/widgets/ua_retail_review_screen.dart';
import 'package:flutter/material.dart';
import 'package:sqlite3/sqlite3.dart';

void main() {
  late Directory dir;
  late File public;
  late File json;
  late UAFoodDbDataSource db;
  final demo = {
    'name': 'Молоко «Тест» 2,5%',
    'store': 'silpo',
    'key': 'silpo-1',
    'basis': 'per_100g',
    'energy_kcal': 54,
    'proteins': 3,
    'fat': 2.5,
    'carbohydrates': 4.7,
  };

  setUp(() {
    dir = Directory.systemTemp.createTempSync('ont-retail-');
    public = File('${dir.path}/public.db');
    final sqlite = sqlite3.open(public.path);
    sqlite.execute(
      File('tools/fooddb/src/fooddb/schema.sql').readAsStringSync(),
    );
    sqlite.dispose();
    db = UAFoodDbDataSource()..openAtPath(public.path);
    json = File('${dir.path}/input.json');
    json.writeAsStringSync(
      jsonEncode({
        'format': 'uafooddb.personal.v1',
        'products': [
          for (var i = 1; i <= 5010; i++) {...demo, 'key': 'silpo-$i'},
        ],
        'review': [
          {'key': 'atb-71', 'name': 'Вершки Північ'},
        ],
      }),
    );
  });
  tearDown(() {
    db.close();
    dir.deleteSync(recursive: true);
  });

  test(
    'background import, preview cancellation, paging, persistence and review isolation',
    () async {
      final cancelled = await db.previewPersonalAsync(json);
      expect(cancelled.count, 5010);
      cancelled.close();
      expect(dir.listSync().whereType<Directory>(), isEmpty);
      expect(db.personalCount, 0);
      final preview = await db.previewPersonalAsync(json);
      db.replacePersonal(preview);
      preview.close();
      expect(
        db.searchByText('Молоко', limit: 2, offset: 5009).single.slug,
        'private-silpo-5010',
      );
      expect(db.searchByText('Тест', limit: 2, offset: 5020), isEmpty);
      db.openAtPath(public.path);
      expect(db.personalCount, 5010);
      expect(db.reviewCount, 1);
      expect(db.searchByText('Вершки'), isEmpty);
      expect(db.findByCodeOrSlug('private-atb-71'), isNull);
      expect(db.reviewPage('АТБ Півн', 0).single.title, 'Вершки Північ');
      expect(db.searchByText('молоко 2,5', limit: 2).length, 2);
      json.writeAsStringSync(
        jsonEncode({
          'format': 'uafooddb.personal.v1',
          'products': [demo],
          'review': [
            {'key': 'silpo-1', 'name': 'Дублікат'},
          ],
        }),
      );
      expect(() => db.previewPersonal(json), throwsFormatException);
      expect(db.personalCount, 5010);
      expect(dir.listSync().whereType<Directory>(), isEmpty);
      db.removePersonal();
      expect(db.reviewCount, 0);
    },
  );

  test('legacy file migrates and remains queryable after reopening', () {
    File('${dir.path}/stores.personal.json').writeAsStringSync(
      jsonEncode({
        'format': 'uafooddb.personal.v1',
        'products': [demo],
      }),
    );
    db.openAtPath(public.path);
    expect(db.personalCount, 1);
    db.openAtPath(public.path);
    expect(db.findByCodeOrSlug('uadb:private-silpo-1')?.energyKcal, 54);
    expect(File('${dir.path}/stores.personal.sqlite').existsSync(), isTrue);
  });

  test('a package volume is not a weight for per-100-g nutrition', () {
    json.writeAsStringSync(
      jsonEncode({
        'format': 'uafooddb.personal.v1',
        'products': [
          {...demo, 'ml': 950},
          {...demo, 'key': 'silpo-2', 'ml': 750, 'basis': 'per_100ml'},
        ],
      }),
    );
    db.replacePersonal(db.previewPersonal(json));
    final milk = db.findByCodeOrSlug('private-silpo-1')!;
    expect(milk.netVolumeMl, 950);
    expect(milk.toMealEntity().mealQuantity, isNull);
    expect(milk.toMealEntity().mealUnit, 'g');
    final drink = db.findByCodeOrSlug('private-silpo-2')!.toMealEntity();
    expect(drink.mealQuantity, '750.0');
    expect(drink.mealUnit, 'ml');
  });

  testWidgets('review remains read-only and can be filtered', (tester) async {
    db.replacePersonal(db.previewPersonal(json));
    await tester.pumpWidget(
      MaterialApp(home: UARetailReviewScreen(catalog: db)),
    );
    expect(find.text('Вершки Північ'), findsOneWidget);
    await tester.enterText(find.byType(TextField), 'йогурт');
    await tester.pump();
    expect(find.text('Збігів немає'), findsOneWidget);
    await tester.enterText(find.byType(TextField), 'верш');
    await tester.pump();
    expect(find.text('Вершки Північ'), findsOneWidget);
  });
}
