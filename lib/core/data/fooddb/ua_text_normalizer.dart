/// Ukrainian text & query normalizer for UAFoodDB FTS5 search.
///
/// Mirrors `tools/fooddb/src/fooddb/normalization/text.py` without using
/// English Porter stemming, preserving Ukrainian letters (`і`, `ї`, `є`, `ґ`).
class UATextNormalizer {
  static final _apostropheRe = RegExp("[\u2019\u02bc\u2018\u201b\u2032\u0060\u00b4]");
  static final _whitespaceRe = RegExp(r'\s+');
  static final _decimalCommaRe = RegExp(r'(?<=\d),(?=\d)');
  static final _quotesRe = RegExp(r'[«»"„“”]+');
  static final _nonSearchPunctRe = RegExp(r"[^\p{L}\p{N}\s'.%]+", unicode: true);
  static final _loneDotRe = RegExp(r'(?<!\d)\.(?!\d)');
  static final _ftsTokenRe = RegExp(r"[\p{L}\p{N}'.]+", unicode: true);

  /// Unifies all Ukrainian apostrophe variants (`’`, `ʼ`, `` ` ``, `′`) to `'`.
  static String normalizeApostrophes(String text) =>
      text.replaceAll(_apostropheRe, "'");

  /// Normalizes Ukrainian query text for matching against `products_fts`.
  static String normalizeQuery(String text) {
    if (text.isEmpty) return '';
    var t = normalizeApostrophes(text).toLowerCase();
    t = t.replaceAll(_decimalCommaRe, '.');
    t = t.replaceAll(_quotesRe, ' ');
    t = t.replaceAll(_nonSearchPunctRe, ' ');
    t = t.replaceAll('%', ' ');
    t = t.replaceAll(_loneDotRe, ' ');
    return t.replaceAll(_whitespaceRe, ' ').trim();
  }

  /// Converts a user search string into safe quoted FTS5 `MATCH` syntax,
  /// immune to SQL injection and FTS5 operator injection.
  static String toSafeFts5Match(String rawQuery, {bool prefixLast = true}) {
    final norm = normalizeQuery(rawQuery);
    if (norm.isEmpty) return '';
    final tokens = _ftsTokenRe
        .allMatches(norm)
        .map((m) => m.group(0)!)
        .where((t) => t.isNotEmpty && t != "'")
        .take(12)
        .toList(growable: false);
    if (tokens.isEmpty) return '';

    final parts = <String>[];
    for (var i = 0; i < tokens.length; i++) {
      final safe = tokens[i].replaceAll('"', '');
      if (safe.isEmpty) continue;
      if (prefixLast && i == tokens.length - 1 && safe.length >= 2) {
        parts.add('"$safe"*');
      } else {
        parts.add('"$safe"');
      }
    }
    return parts.join(' ');
  }

  /// Returns digits-only barcode if [rawQuery] looks like a scanned/typed GTIN.
  static String? extractPureBarcode(String rawQuery) {
    final stripped = rawQuery.trim().replaceAll(RegExp(r'[\s\-]+'), '');
    if (stripped.length >= 8 &&
        stripped.length <= 14 &&
        RegExp(r'^\d+$').hasMatch(stripped)) {
      return stripped;
    }
    return null;
  }
}
