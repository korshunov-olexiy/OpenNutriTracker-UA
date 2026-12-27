from __future__ import annotations

import html
import re
import unicodedata

# All Ukrainian apostrophe variants unified to ASCII straight apostrophe (')
_APOSTROPHE_RE = re.compile(r"[\u2019\u02bc\u2018\u201b\u2032\u0060\u00b4]")
_WHITESPACE_RE = re.compile(r"\s+")
_DECIMAL_COMMA_RE = re.compile(r"(?<=\d),(?=\d)")
_FAT_PERCENT_RE = re.compile(
    r"(?:жирн(?:ість|ості|остю)?\s*)?(\d{1,2}(?:[.,]\d{1,2})?)\s*%",
    re.IGNORECASE,
)
_PROMO_PATTERNS = [
    re.compile(r"\b(?:акція|знижка|новинка|хіт\s+продажів|суперціна|топ\s+продажів|тільки\s+онлайн|ціна\s+тижня)\b", re.IGNORECASE),
    re.compile(r"(?:^|\s)-\d{1,2}%(?:\s|$)"),
    re.compile(r"[\u2700-\u27bf\U0001f300-\U0001faff]+"),
]
_BRAND_NOISE_RE = re.compile(
    r"^(?:тм|tm|торгова\s+марка|бренд)\s+",
    re.IGNORECASE,
)
_QUOTES_RE = re.compile(r'[«»"„“”]+')
_NON_SEARCH_PUNCT_RE = re.compile(r"[^\w\s'.%]+", re.UNICODE)

# KMU 2010 Ukrainian -> Latin basic transliteration map
_UK_TO_LAT: dict[str, str] = {
    "а": "a", "б": "b", "в": "v", "г": "h", "ґ": "g", "д": "d", "е": "e",
    "є": "ye", "ж": "zh", "з": "z", "и": "y", "і": "i", "ї": "yi", "й": "y",
    "к": "k", "л": "l", "м": "m", "н": "n", "о": "o", "п": "p", "р": "r",
    "с": "s", "т": "t", "у": "u", "ф": "f", "х": "kh", "ц": "ts", "ч": "ch",
    "ш": "sh", "щ": "shch", "ь": "", "ю": "yu", "я": "ya", "'": "",
}

_LAT_TO_UK_DIGRAPHS: list[tuple[str, str]] = [
    ("shch", "щ"), ("zh", "ж"), ("kh", "х"), ("ts", "ц"), ("ch", "ч"),
    ("sh", "ш"), ("yu", "ю"), ("ya", "я"), ("ye", "є"), ("yi", "ї"),
]
_LAT_TO_UK_SINGLE: dict[str, str] = {
    "a": "а", "b": "б", "v": "в", "g": "г", "h": "г", "d": "д", "e": "е",
    "z": "з", "y": "и", "i": "і", "k": "к", "l": "л", "m": "м", "n": "н",
    "o": "о", "p": "п", "r": "р", "s": "с", "t": "т", "u": "у", "f": "ф",
    "c": "к", "j": "й", "w": "в",
}


def decode_html_entities(text: str) -> str:
    if not text:
        return ""
    # Unescape up to twice in case of double-encoded entities (&amp;nbsp;)
    once = html.unescape(text)
    return html.unescape(once).replace("\u00a0", " ")


def normalize_unicode(text: str) -> str:
    if not text:
        return ""
    return unicodedata.normalize("NFC", text)


def normalize_apostrophes(text: str) -> str:
    if not text:
        return ""
    return _APOSTROPHE_RE.sub("'", text)


def normalize_whitespace(text: str) -> str:
    if not text:
        return ""
    return _WHITESPACE_RE.sub(" ", text).strip()


def normalize_decimal_separators(text: str) -> str:
    if not text:
        return ""
    return _DECIMAL_COMMA_RE.sub(".", text)


def strip_promo_noise(text: str) -> str:
    if not text:
        return ""
    cleaned = text
    for pattern in _PROMO_PATTERNS:
        cleaned = pattern.sub(" ", cleaned)
    return normalize_whitespace(cleaned)


def normalize_name(text: str) -> str:
    """Clean display name while preserving natural Ukrainian casing and punctuation."""
    if not text:
        return ""
    t = decode_html_entities(text)
    t = normalize_unicode(t)
    t = normalize_apostrophes(t)
    t = strip_promo_noise(t)
    return normalize_whitespace(t)


def normalize_brand(text: str | None) -> str | None:
    if not text:
        return None
    t = normalize_name(text)
    t = _QUOTES_RE.sub("", t)
    t = _BRAND_NOISE_RE.sub("", t)
    t = normalize_whitespace(t)
    return t or None


def normalize_uk_search_text(text: str) -> str:
    """Normalize text for Ukrainian FTS5 indexing & querying (NO English stemming)."""
    if not text:
        return ""
    t = decode_html_entities(text)
    t = normalize_unicode(t)
    t = normalize_apostrophes(t)
    t = t.lower()
    # Unify decimal commas to dots so "2,6%" and "2.6%" match identically
    t = normalize_decimal_separators(t)
    # Remove quotes and punctuation except apostrophe, decimal dot, and %
    t = _QUOTES_RE.sub(" ", t)
    t = _NON_SEARCH_PUNCT_RE.sub(" ", t)
    # Replace % with space so "2.6%" and "2.6" produce the same token "2.6"
    t = t.replace("%", " ")
    # Remove apostrophe inside words as an extra token? Keep primary form AND apostrophe-stripped
    # variant handled during FTS indexing/querying, here keep normalized single apostrophe
    t = re.sub(r"(?<!\d)\.(?!\d)", " ", t)
    return normalize_whitespace(t)


def extract_fat_percent(text: str | None) -> float | None:
    if not text:
        return None
    norm = normalize_decimal_separators(normalize_unicode(text))
    m = _FAT_PERCENT_RE.search(norm)
    if not m:
        return None
    try:
        val = float(m.group(1))
        if 0.0 <= val <= 100.0:
            return round(val, 2)
    except ValueError:
        return None
    return None


def transliterate_uk_to_lat(text: str) -> str:
    if not text:
        return ""
    norm = normalize_apostrophes(normalize_unicode(text)).lower()
    return "".join(_UK_TO_LAT.get(ch, ch) for ch in norm)


def transliterate_lat_to_uk(text: str) -> str:
    if not text:
        return ""
    s = normalize_unicode(text).lower()
    for lat, uk in _LAT_TO_UK_DIGRAPHS:
        s = s.replace(lat, uk)
    return "".join(_LAT_TO_UK_SINGLE.get(ch, ch) for ch in s)


def slugify(text: str, max_len: int = 96) -> str:
    lat = transliterate_uk_to_lat(normalize_decimal_separators(text))
    lat = re.sub(r"[^a-z0-9]+", "-", lat).strip("-")
    if not lat:
        return "item"
    return lat[:max_len].strip("-")
