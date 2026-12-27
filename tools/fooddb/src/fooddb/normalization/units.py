from __future__ import annotations

import math
import re

from fooddb.normalization.text import normalize_decimal_separators

KCAL_TO_KJ = 4.184
SALT_TO_SODIUM_RATIO = 2.5  # 1 g salt = 0.4 g (400 mg) sodium (EU Reg 1169/2011)

_MASS_FACTORS_TO_G: dict[str, float] = {
    "kg": 1000.0,
    "кг": 1000.0,
    "g": 1.0,
    "г": 1.0,
    "гр": 1.0,
    "mg": 1e-3,
    "мг": 1e-3,
    "ug": 1e-6,
    "µg": 1e-6,
    "μg": 1e-6,
    "mcg": 1e-6,
    "мкг": 1e-6,
}

_VOLUME_FACTORS_TO_ML: dict[str, float] = {
    "l": 1000.0,
    "л": 1000.0,
    "dl": 100.0,
    "дл": 100.0,
    "cl": 10.0,
    "сл": 10.0,
    "ml": 1.0,
    "мл": 1.0,
}

_WEIGHT_OR_VOL_RE = re.compile(
    r"(\d+(?:[.,]\d+)?)\s*(кг|kg|гр|г|g|мг|mg|л|l|мл|ml|cl|dl)\b",
    re.IGNORECASE,
)


def parse_float_ua(raw: object) -> float | None:
    if raw is None or isinstance(raw, bool):
        return None
    if isinstance(raw, (int, float)):
        val = float(raw)
        return val if math.isfinite(val) else None
    text = normalize_decimal_separators(str(raw).strip())
    if not text:
        return None
    # Strip trailing unit or non-numeric decorations only if leading number is clean
    m = re.match(r"^[<>~≈]?\s*(-?\d+(?:\.\d+)?)", text)
    if not m:
        return None
    try:
        val = float(m.group(1))
        return val if math.isfinite(val) else None
    except ValueError:
        return None


def convert_mass(value: float, from_unit: str, to_unit: str = "g") -> float:
    fu = from_unit.strip().lower()
    tu = to_unit.strip().lower()
    if fu not in _MASS_FACTORS_TO_G or tu not in _MASS_FACTORS_TO_G:
        raise ValueError(f"Unsupported mass unit conversion: {from_unit} -> {to_unit}")
    grams = value * _MASS_FACTORS_TO_G[fu]
    return round(grams / _MASS_FACTORS_TO_G[tu], 9)


def convert_volume(value: float, from_unit: str, to_unit: str = "ml") -> float:
    fu = from_unit.strip().lower()
    tu = to_unit.strip().lower()
    if fu not in _VOLUME_FACTORS_TO_ML or tu not in _VOLUME_FACTORS_TO_ML:
        raise ValueError(f"Unsupported volume unit conversion: {from_unit} -> {to_unit}")
    ml = value * _VOLUME_FACTORS_TO_ML[fu]
    return round(ml / _VOLUME_FACTORS_TO_ML[tu], 9)


def kcal_to_kj(kcal: float) -> float:
    return round(kcal * KCAL_TO_KJ, 2)


def kj_to_kcal(kj: float) -> float:
    return round(kj / KCAL_TO_KJ, 2)


def salt_g_to_sodium_mg(salt_g: float) -> float:
    return round((salt_g / SALT_TO_SODIUM_RATIO) * 1000.0, 2)


def sodium_mg_to_salt_g(sodium_mg: float) -> float:
    return round((sodium_mg / 1000.0) * SALT_TO_SODIUM_RATIO, 4)


def parse_weight_or_volume(text: str | None) -> tuple[float | None, float | None]:
    """Extract (net_weight_g, net_volume_ml) from package size strings like '180г', '0,9 л', '900 мл'."""
    if not text:
        return None, None
    matches = list(_WEIGHT_OR_VOL_RE.finditer(text))
    if not matches:
        return None, None
    # Prefer the last explicit measurement (e.g. '12 шт (360 г)' -> 360 г)
    weight_g: float | None = None
    volume_ml: float | None = None
    for m in matches:
        val = parse_float_ua(m.group(1))
        unit = m.group(2).lower()
        if val is None or val <= 0:
            continue
        if unit in _MASS_FACTORS_TO_G:
            weight_g = round(convert_mass(val, unit, "g"), 2)
        elif unit in _VOLUME_FACTORS_TO_ML:
            volume_ml = round(convert_volume(val, unit, "ml"), 2)
    return weight_g, volume_ml
