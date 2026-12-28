import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:opennutritracker/generated/l10n.dart';
import 'package:opennutritracker/features/onboarding/presentation/widgets/onboarding_body_measurements_page_body.dart';
import '../../../../helpers/test_l10n.dart';

void main() {
  testWidgets('Case 1: Value is null', (WidgetTester tester) async {
    final showErrors = ValueNotifier<int>(0);
    addTearDown(showErrors.dispose);
    await tester.pumpWidget(
      MaterialApp(
        localizationsDelegates: const [S.delegate],
        home: Scaffold(
          body: OnboardingBodyMeasurementsPageBody(
            setButtonContent: (_, _, _, _, _, _, _) {},
            showErrorsSignal: showErrors,
          ),
        ),
      ),
    );

    final form = find.byType(Form).first;
    tester.state<FormState>(form).validate();
    await tester.pump();
    expect(find.text(l10nEn.onboardingWrongHeightLabel), findsNothing);

    showErrors.value++;
    await tester.pump();

    expect(find.text(l10nEn.onboardingWrongHeightLabel), findsOneWidget);
  });

  testWidgets('Imperial unit selectors are absent (Ukrainian metric only)', (
    WidgetTester tester,
  ) async {
    await tester.pumpWidget(
      MaterialApp(
        localizationsDelegates: const [S.delegate],
        home: Scaffold(
          body: OnboardingBodyMeasurementsPageBody(
            setButtonContent: (_, _, _, _, _, _, _) {},
          ),
        ),
      ),
    );

    expect(find.byType(ToggleButtons), findsNothing);
    expect(find.text(l10nEn.ftLabel), findsNothing);
    expect(find.text(l10nEn.lbsLabel), findsNothing);
    expect(find.text(l10nEn.stLabel), findsNothing);
  });

  testWidgets('Case 5: Value is empty string with metric cm units', (
    WidgetTester tester,
  ) async {
    final showErrors = ValueNotifier<int>(0);
    addTearDown(showErrors.dispose);
    await tester.pumpWidget(
      MaterialApp(
        localizationsDelegates: const [S.delegate],
        home: Scaffold(
          body: OnboardingBodyMeasurementsPageBody(
            setButtonContent: (_, _, _, _, _, _, _) {},
            showErrorsSignal: showErrors,
          ),
        ),
      ),
    );

    final heightField = find.byType(TextFormField).first;
    await tester.enterText(heightField, '');
    await tester.pump();

    showErrors.value++;
    await tester.pump();

    expect(find.text(l10nEn.onboardingWrongHeightLabel), findsOneWidget);
  });

  testWidgets('Case 6: Value is below minimum height in cm', (
    WidgetTester tester,
  ) async {
    final showErrors = ValueNotifier<int>(0);
    addTearDown(showErrors.dispose);
    await tester.pumpWidget(
      MaterialApp(
        localizationsDelegates: const [S.delegate],
        home: Scaffold(
          body: OnboardingBodyMeasurementsPageBody(
            setButtonContent: (_, _, _, _, _, _, _) {},
            showErrorsSignal: showErrors,
          ),
        ),
      ),
    );

    final heightField = find.byType(TextFormField).first;
    await tester.enterText(heightField, '9');
    await tester.pump();

    showErrors.value++;
    await tester.pump();

    expect(find.text(l10nEn.onboardingWrongHeightLabel), findsOneWidget);
  });

  testWidgets('Case 7: Metric cm height and kg weight are valid', (
    WidgetTester tester,
  ) async {
    final showErrors = ValueNotifier<int>(0);
    addTearDown(showErrors.dispose);
    await tester.pumpWidget(
      MaterialApp(
        localizationsDelegates: const [S.delegate],
        home: Scaffold(
          body: OnboardingBodyMeasurementsPageBody(
            setButtonContent: (_, _, _, _, _, _, _) {},
            showErrorsSignal: showErrors,
          ),
        ),
      ),
    );

    final heightField = find.byType(TextFormField).first;
    await tester.enterText(heightField, '175');
    await tester.pump();

    final weightField = find.byType(TextFormField).at(1);
    await tester.enterText(weightField, '75');
    await tester.pump();

    final form = find.byType(Form).first;
    final state = tester.state<FormState>(form);
    final isValid = state.validate();
    await tester.pump();

    expect(isValid, isTrue);
    expect(find.text(l10nEn.onboardingWrongHeightLabel), findsNothing);
  });

  testWidgets('Weight field: metric accepts decimal input with dot (65.5 kg)', (
    WidgetTester tester,
  ) async {
    await tester.pumpWidget(
      MaterialApp(
        localizationsDelegates: const [S.delegate],
        home: Scaffold(
          body: OnboardingBodyMeasurementsPageBody(
            setButtonContent: (_, _, _, _, _, _, _) {},
          ),
        ),
      ),
    );

    final weightField = find.byType(TextFormField).at(1);
    await tester.enterText(weightField, '65.5');
    await tester.pump();

    final weightForm = find.byType(Form).at(1);
    final isValid = tester.state<FormState>(weightForm).validate();
    await tester.pump();

    expect(find.text('65.5'), findsOneWidget);
    expect(isValid, isTrue);
    expect(find.text(l10nEn.onboardingWrongWeightLabel), findsNothing);
  });

  testWidgets(
    'Weight field: metric accepts decimal input with comma (65,5 kg)',
    (WidgetTester tester) async {
      await tester.pumpWidget(
        MaterialApp(
          localizationsDelegates: const [S.delegate],
          home: Scaffold(
            body: OnboardingBodyMeasurementsPageBody(
              setButtonContent: (_, _, _, _, _, _, _) {},
            ),
          ),
        ),
      );

      final weightField = find.byType(TextFormField).at(1);
      await tester.enterText(weightField, '65,5');
      await tester.pump();

      final weightForm = find.byType(Form).at(1);
      final isValid = tester.state<FormState>(weightForm).validate();
      await tester.pump();

      expect(find.text('65,5'), findsOneWidget);
      expect(isValid, isTrue);
      expect(find.text(l10nEn.onboardingWrongWeightLabel), findsNothing);
    },
  );

  testWidgets('Weight field: zero is rejected (below minWeight=2)', (
    WidgetTester tester,
  ) async {
    final showErrors = ValueNotifier<int>(0);
    addTearDown(showErrors.dispose);
    await tester.pumpWidget(
      MaterialApp(
        localizationsDelegates: const [S.delegate],
        home: Scaffold(
          body: OnboardingBodyMeasurementsPageBody(
            setButtonContent: (_, _, _, _, _, _, _) {},
            showErrorsSignal: showErrors,
          ),
        ),
      ),
    );

    final weightField = find.byType(TextFormField).at(1);
    await tester.enterText(weightField, '0');
    await tester.pump();
    expect(
      find.text(l10nEn.onboardingWrongWeightLabel),
      findsNothing,
      reason: 'no error while the field still has focus',
    );

    showErrors.value++;
    await tester.pump();

    expect(find.text(l10nEn.onboardingWrongWeightLabel), findsOneWidget);
  });
}
