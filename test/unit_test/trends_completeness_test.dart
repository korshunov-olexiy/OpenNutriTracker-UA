import 'package:flutter_test/flutter_test.dart';
import 'package:opennutritracker/features/trends/presentation/trends_calc.dart';

void main() {
  group('dataCompletenessStats', () {
    test('excludes empty untracked days from rolling averages', () {
      final stats = dataCompletenessStats(
        [
          (kcal: 2000.0, proteinG: 120.0, fatG: 70.0, carbsG: 220.0, hasConsumed: true),
          (kcal: 2200.0, proteinG: 140.0, fatG: 80.0, carbsG: 240.0, hasConsumed: true),
          (kcal: 0.0, proteinG: 0.0, fatG: 0.0, carbsG: 0.0, hasConsumed: false),
        ],
        7,
      );

      expect(stats.trackedDays, 2);
      expect(stats.windowDays, 7);
      expect(stats.completenessPct, closeTo(28.57, 0.05));
      expect(stats.avgKcal, closeTo(2100.0, 0.01));
      expect(stats.avgProteinG, closeTo(130.0, 0.01));
      expect(stats.avgFatG, closeTo(75.0, 0.01));
      expect(stats.avgCarbsG, closeTo(230.0, 0.01));
    });

    test('returns null averages when no days have consumed entries', () {
      final stats = dataCompletenessStats(const [], 14);
      expect(stats.trackedDays, 0);
      expect(stats.completenessPct, 0.0);
      expect(stats.avgKcal, isNull);
      expect(stats.avgProteinG, isNull);
    });
  });
}
