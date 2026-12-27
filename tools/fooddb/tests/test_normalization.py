from pathlib import Path

from fooddb.normalization import (
    SynonymDictionary,
    convert_mass,
    convert_volume,
    decode_html_entities,
    extract_fat_percent,
    kcal_to_kj,
    kj_to_kcal,
    normalize_apostrophes,
    normalize_brand,
    normalize_decimal_separators,
    normalize_name,
    normalize_uk_search_text,
    parse_float_ua,
    parse_weight_or_volume,
    salt_g_to_sodium_mg,
    sodium_mg_to_salt_g,
    strip_promo_noise,
    transliterate_uk_to_lat,
)


def test_html_entities_and_unicode() -> None:
    assert decode_html_entities("Молоко &laquo;Яготинське&raquo;&nbsp;2,6%") == "Молоко «Яготинське» 2,6%"
    assert decode_html_entities("Сир &amp;nbsp;кисломолочний") == "Сир  кисломолочний"


def test_ukrainian_apostrophes_unified() -> None:
    variants = ["м'ясо", "м’ясо", "мʼясо", "м`ясо", "м′ясо"]
    normalized = {normalize_apostrophes(v) for v in variants}
    assert normalized == {"м'ясо"}
    search_forms = {normalize_uk_search_text(v) for v in variants}
    assert search_forms == {"м'ясо"}


def test_decimal_comma_and_fat_percent() -> None:
    assert normalize_decimal_separators("2,6%") == "2.6%"
    assert normalize_uk_search_text("яготинське 2,6%") == normalize_uk_search_text("яготинське 2.6")
    assert extract_fat_percent("Масло солодковершкове «Яготинське» екстра 82,5%") == 82.5
    assert extract_fat_percent("Молоко 2.6% ультрапастеризоване") == 2.6
    assert parse_float_ua("3,25 г") == 3.25


def test_promo_cleanup_and_brand() -> None:
    cleaned = normalize_name("АКЦІЯ! Молоко «Яготинське» 2,6% -25% Хіт продажів")
    assert "АКЦІЯ" not in cleaned
    assert "-25%" not in cleaned
    assert "Молоко" in cleaned
    assert normalize_brand("ТМ «Яготинське»") == "Яготинське"


def test_unit_conversions() -> None:
    assert convert_mass(1.5, "кг", "г") == 1500.0
    assert convert_mass(500, "мг", "г") == 0.5
    assert convert_mass(100, "мкг", "mg") == 0.1
    assert convert_volume(0.9, "л", "мл") == 900.0
    assert kcal_to_kj(100) == 418.4
    assert kj_to_kcal(418.4) == 100.0
    assert salt_g_to_sodium_mg(2.5) == 1000.0
    assert sodium_mg_to_salt_g(1000.0) == 2.5
    assert parse_weight_or_volume("Масло 180г") == (180.0, None)
    assert parse_weight_or_volume("Молоко 0,9 л") == (None, 900.0)


def test_synonyms_and_transliteration() -> None:
    cfg = Path(__file__).resolve().parent.parent / "config" / "ua_synonyms.json"
    sd = SynonymDictionary.from_json_file(cfg)
    expanded = sd.expand_text("Сир кисломолочний 5%")
    assert "творог" in expanded
    assert "яготин" in sd.expand_text("Молоко Яготинське 2,6%")
    assert transliterate_uk_to_lat("Борщ") == "borshch"
