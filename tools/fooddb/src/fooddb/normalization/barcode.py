from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from fooddb.models import BarcodeRecord

_DIGITS_ONLY_RE = re.compile(r"^\d+$")
_STRIP_SEPARATORS_RE = re.compile(r"[\s\-]+")


def compute_gtin_check_digit(payload: str) -> int:
    """Compute GS1 Mod-10 check digit for GTIN payload (digits excluding check digit)."""
    if not payload or not _DIGITS_ONLY_RE.match(payload):
        raise ValueError(f"Invalid GTIN payload: {payload!r}")
    total = 0
    for idx, ch in enumerate(reversed(payload)):
        weight = 3 if idx % 2 == 0 else 1
        total += int(ch) * weight
    return (10 - (total % 10)) % 10


def expand_upce_to_upca(upce: str) -> str | None:
    """Expand an 8-digit UPC-E (with leading number system 0/1 and trailing check digit) to 12-digit UPC-A."""
    if len(upce) != 8 or not _DIGITS_ONLY_RE.match(upce):
        return None
    ns = upce[0]
    if ns not in ("0", "1"):
        return None
    d1, d2, d3, d4, d5, d6 = upce[1:7]
    check = upce[7]
    if d6 in ("0", "1", "2"):
        body = f"{ns}{d1}{d2}{d6}0000{d3}{d4}{d5}"
    elif d6 == "3":
        body = f"{ns}{d1}{d2}{d3}00000{d4}{d5}"
    elif d6 == "4":
        body = f"{ns}{d1}{d2}{d3}{d4}00000{d5}"
    else:
        body = f"{ns}{d1}{d2}{d3}{d4}{d5}0000{d6}"
    return f"{body}{check}"


def validate_gtin(code: str) -> bool:
    """Validate check digit for EAN-8 (8), UPC-A (12), EAN-13 (13), GTIN-14 (14), or UPC-E (8)."""
    if not code:
        return False
    cleaned = _STRIP_SEPARATORS_RE.sub("", code.strip())
    if not _DIGITS_ONLY_RE.match(cleaned):
        return False
    if len(cleaned) in (8, 12, 13, 14):
        expected = compute_gtin_check_digit(cleaned[:-1])
        if int(cleaned[-1]) == expected:
            return True
        if len(cleaned) == 8:
            expanded = expand_upce_to_upca(cleaned)
            if expanded is not None:
                return int(expanded[-1]) == compute_gtin_check_digit(expanded[:-1])
        return False
    return False


def classify_and_validate_barcode(
    raw_code: str | None,
    source_code: str = "",
    allow_internal: bool = False,
) -> BarcodeRecord | None:
    """Normalize and validate a GTIN/EAN/UPC barcode. Never promotes store SKUs to EAN/GTIN."""
    if not raw_code:
        return None
    cleaned = _STRIP_SEPARATORS_RE.sub("", str(raw_code).strip())
    if not cleaned or not _DIGITS_ONLY_RE.match(cleaned):
        return None

    length = len(cleaned)
    if length == 13:
        btype = "EAN-13"
        valid = validate_gtin(cleaned)
    elif length == 12:
        btype = "UPC-A"
        valid = validate_gtin(cleaned)
    elif length == 14:
        btype = "GTIN-14"
        valid = validate_gtin(cleaned)
    elif length == 8:
        # Distinguish EAN-8 vs UPC-E
        if int(cleaned[-1]) == compute_gtin_check_digit(cleaned[:-1]):
            btype = "EAN-8"
            valid = True
        else:
            expanded = expand_upce_to_upca(cleaned)
            if expanded is not None and int(expanded[-1]) == compute_gtin_check_digit(expanded[:-1]):
                btype = "UPC-E"
                valid = True
            else:
                btype = "EAN-8"
                valid = False
    else:
        if not allow_internal:
            return None
        btype = "INTERNAL"
        valid = False

    if not valid and not allow_internal:
        return None

    return BarcodeRecord(
        barcode=cleaned,
        barcode_type=btype,
        checksum_valid=valid,
        is_primary=valid,
        source_code=source_code,
    )


@dataclass(frozen=True)
class WeightedBarcodeMatch:
    store_code: str
    plu_code: str
    value_type: str
    value: float
    weight_grams: float | None
    price_uah: float | None


def decode_weighted_barcode(
    barcode: str,
    rules: list[dict[str, Any]],
    store_code: str | None = None,
) -> WeightedBarcodeMatch | None:
    """Decode a weighted/variable-measure barcode using ONLY explicit per-store rules."""
    cleaned = _STRIP_SEPARATORS_RE.sub("", barcode.strip())
    if not _DIGITS_ONLY_RE.match(cleaned) or not validate_gtin(cleaned):
        return None

    for rule in rules:
        if not rule.get("enabled", True):
            continue
        if store_code and rule.get("store_code") != store_code:
            continue
        req_len = int(rule.get("barcode_length", 13))
        prefix = str(rule.get("prefix", ""))
        if len(cleaned) != req_len or not cleaned.startswith(prefix):
            continue

        plu_start = int(rule["plu_start"])
        plu_len = int(rule["plu_length"])
        val_start = int(rule["value_start"])
        val_len = int(rule["value_length"])
        divisor = float(rule.get("value_divisor", 1.0))
        value_type = str(rule["value_type"])

        plu_code = cleaned[plu_start : plu_start + plu_len]
        raw_val = int(cleaned[val_start : val_start + val_len])
        val = raw_val / divisor if divisor else float(raw_val)

        weight_grams: float | None = None
        price_uah: float | None = None
        if value_type == "weight_g":
            weight_grams = val
        elif value_type == "weight_kg_3dec":
            weight_grams = val * 1000.0
        elif value_type == "price_kopiyka":
            price_uah = val / 100.0

        return WeightedBarcodeMatch(
            store_code=str(rule["store_code"]),
            plu_code=plu_code,
            value_type=value_type,
            value=val,
            weight_grams=weight_grams,
            price_uah=price_uah,
        )
    return None
