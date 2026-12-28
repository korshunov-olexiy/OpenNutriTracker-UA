import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:flutter_localizations/flutter_localizations.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:opennutritracker/core/utils/ai_credential_storage.dart';
import 'package:opennutritracker/core/utils/ai_model_list_api.dart';
import 'package:opennutritracker/core/utils/gemini_endpoint.dart';
import 'package:opennutritracker/features/settings/presentation/widgets/ai_assist_dialog.dart';
import 'package:opennutritracker/generated/l10n.dart';

class _MemorySecureStorage extends Fake implements FlutterSecureStorage {
  final Map<String, String> store = {};

  @override
  Future<String?> read({
    required String key,
    AppleOptions? iOptions,
    AndroidOptions? aOptions,
    LinuxOptions? lOptions,
    WebOptions? webOptions,
    AppleOptions? mOptions,
    WindowsOptions? wOptions,
  }) async => store[key];

  @override
  Future<void> write({
    required String key,
    required String? value,
    AppleOptions? iOptions,
    AndroidOptions? aOptions,
    LinuxOptions? lOptions,
    WebOptions? webOptions,
    AppleOptions? mOptions,
    WindowsOptions? wOptions,
  }) async {
    if (value == null) {
      store.remove(key);
    } else {
      store[key] = value;
    }
  }

  @override
  Future<void> delete({
    required String key,
    AppleOptions? iOptions,
    AndroidOptions? aOptions,
    LinuxOptions? lOptions,
    WebOptions? webOptions,
    AppleOptions? mOptions,
    WindowsOptions? wOptions,
  }) async {
    store.remove(key);
  }
}

Widget _app(
  AiCredentialStorage storage, {
  required AiModelListApi modelList,
  Locale locale = const Locale('uk'),
}) => MaterialApp(
  locale: locale,
  localizationsDelegates: const [
    S.delegate,
    GlobalMaterialLocalizations.delegate,
    GlobalWidgetsLocalizations.delegate,
    GlobalCupertinoLocalizations.delegate,
  ],
  supportedLocales: S.supportedLocales,
  home: Scaffold(
    body: AiAssistDialog(storage: storage, modelList: modelList),
  ),
);

void main() {
  testWidgets(
    'selecting Google Gemini and entering API key loads real models list and saves choice',
    (tester) async {
      final backing = _MemorySecureStorage();
      final storage = AiCredentialStorage(backing);
      Uri? requestedUri;
      String? authHeader;

      final modelList = AiModelListApi(
        client: MockClient((request) async {
          requestedUri = request.url;
          authHeader = request.headers['authorization'];
          return http.Response(
            jsonEncode({
              'object': 'list',
              'data': [
                {'id': 'models/gemini-2.5-flash'},
                {'id': 'models/gemini-2.5-pro'},
                {'id': 'models/text-embedding-004'},
              ],
            }),
            200,
          );
        }),
      );

      await tester.pumpWidget(_app(storage, modelList: modelList));
      await tester.pumpAndSettle();

      // Opening dialog must not fetch anything.
      expect(requestedUri, isNull);

      // Select Google Gemini provider.
      await tester.tap(find.text('Google Gemini'));
      await tester.pumpAndSettle();
      expect(requestedUri, isNull);

      // Paste API key; debounced live fetch should load models automatically.
      final keyField = find.byWidgetPredicate(
        (w) => w is TextField && w.obscureText,
      );
      await tester.enterText(keyField, 'AIzaSyFakeStudioKey123456789');
      await tester.pump(const Duration(milliseconds: 600));
      await tester.pumpAndSettle();

      expect(requestedUri, geminiModelsEndpoint);
      expect(authHeader, 'Bearer AIzaSyFakeStudioKey123456789');
      final flashRow = find.widgetWithText(
        RadioListTile<String>,
        'gemini-2.5-flash',
      );
      final proRow = find.widgetWithText(
        RadioListTile<String>,
        'gemini-2.5-pro',
      );
      expect(flashRow, findsOneWidget);
      expect(proRow, findsOneWidget);
      expect(find.text('text-embedding-004'), findsNothing);

      // Pick a real model from the fetched list.
      await tester.ensureVisible(flashRow);
      await tester.tap(flashRow);
      await tester.pumpAndSettle();

      // Tap OK -> consent screen -> agree.
      await tester.tap(find.text('OK'));
      await tester.pumpAndSettle();
      await tester.ensureVisible(find.byType(FilledButton));
      await tester.tap(find.byType(FilledButton));
      await tester.pumpAndSettle();

      final selection = await storage.readSelection();
      expect(selection, isNotNull);
      expect(selection!.provider, AiProvider.gemini);
      expect(selection.apiKey, 'AIzaSyFakeStudioKey123456789');
      expect(selection.modelId, 'gemini-2.5-flash');
    },
  );

  testWidgets('rejected Gemini API key shows clear error message', (
    tester,
  ) async {
    final storage = AiCredentialStorage(_MemorySecureStorage());
    await storage.setActiveProvider(AiProvider.gemini);

    final modelList = AiModelListApi(
      client: MockClient((_) async => http.Response('{"error":{}}', 401)),
    );

    await tester.pumpWidget(
      _app(storage, modelList: modelList, locale: const Locale('en')),
    );
    await tester.pumpAndSettle();

    final keyField = find.byWidgetPredicate(
      (w) => w is TextField && w.obscureText,
    );
    await tester.enterText(keyField, 'AIzaSyInvalidKey123456789');
    await tester.pump(const Duration(milliseconds: 600));
    await tester.pumpAndSettle();

    expect(
      find.text(
        'Google Gemini rejected the request. Check your API key and try again.',
      ),
      findsOneWidget,
    );
  });
}
