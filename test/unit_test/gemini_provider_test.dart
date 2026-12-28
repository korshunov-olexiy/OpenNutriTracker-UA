import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:opennutritracker/core/presentation/ai_assist_summary.dart';
import 'package:opennutritracker/core/utils/ai_credential_storage.dart';
import 'package:opennutritracker/core/utils/ai_model_catalogue.dart';
import 'package:opennutritracker/core/utils/gemini_endpoint.dart';
import 'package:opennutritracker/features/add_meal/data/meal_items_api_factory.dart';
import 'package:opennutritracker/features/add_meal/data/openai_compatible_meal_items_api.dart';
import 'package:opennutritracker/features/add_meal/domain/meal_items_api.dart';
import 'package:opennutritracker/features/add_meal/util/meal_photo_encoder.dart';
import 'package:opennutritracker/generated/l10n.dart';

class _InMemorySecureStorage extends Fake implements FlutterSecureStorage {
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

void main() {
  group('normalizeGeminiModelIds', () {
    test('strips models/ prefix, deduplicates, and filters non-chat models', () {
      final result = normalizeGeminiModelIds([
        'models/gemini-2.5-flash',
        'gemini-2.5-pro',
        'models/gemini-2.5-flash',
        'models/text-embedding-004',
        'models/gemini-embedding-001',
        'models/aqa',
        'models/imagen-3.0-generate-002',
        'models/veo-2.0-generate-001',
        'models/gemini-2.5-flash-preview-tts',
        'models/gemma-3-27b-it',
      ]);

      expect(result, [
        'gemini-2.5-flash',
        'gemini-2.5-pro',
        'gemma-3-27b-it',
      ]);
    });

    test('falls back to all normalized IDs when filter would empty the list', () {
      final result = normalizeGeminiModelIds(['models/text-embedding-004']);
      expect(result, ['text-embedding-004']);
    });
  });

  group('AiProvider.gemini storage and consent', () {
    late _InMemorySecureStorage backing;
    late AiCredentialStorage storage;

    setUp(() {
      backing = _InMemorySecureStorage();
      storage = AiCredentialStorage(backing);
    });

    test('requires both API key and selected model, plus Google consent', () async {
      await storage.setActiveProvider(AiProvider.gemini);
      expect((await storage.readSummary()).configured, isFalse);
      expect(await storage.readSelection(), isNull);

      // Key alone is not enough without a chosen model.
      await storage.writeApiKey('AIzaSyTestKey123456', provider: AiProvider.gemini);
      expect((await storage.readSummary()).configured, isFalse);

      // Atomic configuration writes both key and model, still gated on Google consent.
      final changed = await storage.writeGeminiConfiguration(
        apiKey: 'AIzaSyTestKey123456',
        model: 'gemini-2.5-flash',
      );
      expect(changed, isTrue);
      final beforeConsent = await storage.readSummary();
      expect(beforeConsent.configured, isTrue);
      expect(beforeConsent.enabled, isFalse);

      // Generic consent without Google provider is not enough for Gemini.
      await storage.setTermsAccepted(true);
      expect(await storage.readSelection(), isNull);

      // Google-aware consent activates Gemini.
      await storage.setTermsAccepted(true, provider: AiProvider.gemini);
      final selection = await storage.readSelection();
      expect(selection, isNotNull);
      expect(selection!.provider, AiProvider.gemini);
      expect(selection.apiKey, 'AIzaSyTestKey123456');
      expect(selection.modelId, 'gemini-2.5-flash');
    });

    test('has no hardcoded catalogue list and uses JPEG photo encoding', () {
      expect(AiModelCatalogue.forProvider(AiProvider.gemini), isEmpty);
      expect(AiModelCatalogue.defaultFor(AiProvider.gemini), isNull);
      expect(
        MealPhotoFormat.forProvider(AiProvider.gemini),
        MealPhotoFormat.jpeg,
      );
    });
  });

  group('AiProvider.gemini factory, subtitle, and disclosure', () {
    test('targets Google Gemini OpenAI-compatible endpoint with named tool_choice', () async {
      Uri? capturedUrl;
      Map<String, String>? capturedHeaders;
      Map<String, dynamic>? capturedBody;

      final client = MockClient((request) async {
        capturedUrl = request.url;
        capturedHeaders = request.headers;
        capturedBody = jsonDecode(request.body) as Map<String, dynamic>;
        return http.Response(
          jsonEncode({
            'choices': [
              {
                'finish_reason': 'tool_calls',
                'message': {
                  'tool_calls': [
                    {
                      'function': {
                        'name': 'log_meal_items',
                        'arguments': '{"items":[]}',
                      },
                    },
                  ],
                },
              },
            ],
          }),
          200,
        );
      });

      final api = mealItemsApiFor(
        client,
        const AiSelection(
          provider: AiProvider.gemini,
          apiKey: 'AIzaSyLiveKey123456',
          modelId: 'gemini-2.5-flash',
        ),
      ) as OpenAiCompatibleMealItemsApi;

      expect(api.timeout, geminiTimeout);
      await api.requestItems(
        content: const MealTextContent('борщ'),
        system: 'system',
      );

      expect(capturedUrl, geminiChatCompletionsEndpoint);
      expect(capturedHeaders!['authorization'], 'Bearer AIzaSyLiveKey123456');
      expect(capturedBody!['model'], 'gemini-2.5-flash');
      expect(capturedBody!['max_tokens'], 4096);
      expect(capturedBody!['tool_choice'], {
        'type': 'function',
        'function': {'name': 'log_meal_items'},
      });
    });

    test('maps HTTP 400 API_KEY_INVALID to MealInterpreterFailure.auth', () async {
      final api = mealItemsApiFor(
        MockClient(
          (_) async => http.Response(
            '[{"error":{"code":400,"details":[{"reason":"API_KEY_INVALID"}]}}]',
            400,
          ),
        ),
        const AiSelection(
          provider: AiProvider.gemini,
          apiKey: 'bad-key',
          modelId: 'gemini-2.5-flash',
        ),
      );

      await expectLater(
        () => api.requestItems(
          content: const MealTextContent('toast'),
          system: 'system',
        ),
        throwsA(
          isA<MealInterpreterException>().having(
            (e) => e.failure,
            'failure',
            MealInterpreterFailure.auth,
          ),
        ),
      );
    });

    test('renders Google Gemini subtitle and disclosure in EN and UK', () {
      for (final locale in const [Locale('en'), Locale('uk')]) {
        final s = lookupS(locale);
        expect(
          aiAssistSubtitle(
            s,
            configured: true,
            enabled: true,
            provider: AiProvider.gemini,
          ),
          contains('Google Gemini'),
        );
        expect(
          aiDisclosureFor(s, provider: AiProvider.gemini),
          contains('Google'),
        );
      }
    });
  });
}
