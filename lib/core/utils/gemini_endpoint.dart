/// Google's OpenAI-compatible Gemini endpoint, which people reach through
/// the dedicated Gemini provider or "your own server" (#1253, #1257).
const geminiOpenAiCompatibleHost = 'generativelanguage.googleapis.com';

/// Chat completions endpoint for Google AI Studio's OpenAI-compatible Gemini API.
final geminiChatCompletionsEndpoint = Uri.parse(
  'https://$geminiOpenAiCompatibleHost/v1beta/openai/chat/completions',
);

/// Model listing endpoint for Google AI Studio's OpenAI-compatible Gemini API.
final geminiModelsEndpoint = Uri.parse(
  'https://$geminiOpenAiCompatibleHost/v1beta/openai/models',
);

/// Normalizes model IDs returned by Google Gemini's `/models` endpoint:
/// strips any leading `models/` prefix, removes duplicates while keeping order,
/// and filters out non-chat models (embeddings, image/video/audio generators)
/// unless filtering would empty the list.
List<String> normalizeGeminiModelIds(List<String> rawIds) {
  final normalized = <String>[];
  final seen = <String>{};
  for (final raw in rawIds) {
    final trimmed = raw.trim();
    if (trimmed.isEmpty) continue;
    final id = trimmed.startsWith('models/')
        ? trimmed.substring('models/'.length)
        : trimmed;
    if (id.isNotEmpty && seen.add(id)) {
      normalized.add(id);
    }
  }
  final chatCapable = normalized.where((id) {
    final lower = id.toLowerCase();
    return !lower.contains('embedding') &&
        lower != 'aqa' &&
        !lower.startsWith('imagen-') &&
        !lower.startsWith('veo-') &&
        !lower.startsWith('lyria-') &&
        !lower.contains('-tts');
  }).toList();
  return chatCapable.isNotEmpty ? chatCapable : normalized;
}

/// Whether [endpoint] is Google's hosted Gemini API rather than a server the
/// user runs.
///
/// **One check for both places that depend on it**: the request asks for the
/// tool by name only here, and the disclosure names Google as the recipient
/// only here. Two copies of the match could disagree, and the one that drifted
/// would either break Gemini or tell someone sending their meals to Google
/// that no third party receives them.
///
/// Matched on the exact host, so a look-alike such as
/// `generativelanguage.googleapis.com.example.org` is not Google.
bool isGeminiEndpoint(Uri endpoint) =>
    canonicalHost(endpoint) == geminiOpenAiCompatibleHost;

/// [uri]'s host in the one form every comparison of hosts uses.
///
/// `Uri` already lower-cases it, but keeps a terminal root dot, and
/// `example.org.` is the same name as `example.org` written absolutely: DNS
/// reaches the same machine either way. One trailing dot is dropped, and only
/// one — a name ending in two is not a valid absolute form.
///
/// Shared so the checks that decide who is on the other end cannot disagree
/// about it: whether an address is Google's, and whether a stored key
/// belongs to the server being typed.
String canonicalHost(Uri uri) {
  final host = uri.host;
  return host.endsWith('.') ? host.substring(0, host.length - 1) : host;
}
