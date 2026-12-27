import json
from pathlib import Path

from fooddb.normalization.barcode import (
    classify_and_validate_barcode,
    compute_gtin_check_digit,
    decode_weighted_barcode,
    validate_gtin,
)


def test_gtin_checksum_valid_formats() -> None:
    # Real GS1 EAN-13 (482 prefix) with valid check digit
    base12 = "482002470001"
    ean13 = base12 + str(compute_gtin_check_digit(base12))
    assert validate_gtin(ean13) is True
    rec = classify_and_validate_barcode(ean13, source_code="openfoodfacts")
    assert rec is not None
    assert rec.barcode_type == "EAN-13"
    assert rec.checksum_valid is True

    # Invalid check digit rejected
    bad_ean13 = base12 + str((int(ean13[-1]) + 1) % 10)
    assert validate_gtin(bad_ean13) is False
    assert classify_and_validate_barcode(bad_ean13) is None

    # Valid EAN-8
    base7 = "4820012"
    ean8 = base7 + str(compute_gtin_check_digit(base7))
    rec8 = classify_and_validate_barcode(ean8)
    assert rec8 is not None and rec8.barcode_type == "EAN-8" and rec8.checksum_valid

    # Valid UPC-A (12 digits)
    base11 = "03600029145"
    upca = base11 + str(compute_gtin_check_digit(base11))
    rec12 = classify_and_validate_barcode(upca)
    assert rec12 is not None and rec12.barcode_type == "UPC-A" and rec12.checksum_valid

    # Valid GTIN-14
    base13 = "0" + base12
    gtin14 = base13 + str(compute_gtin_check_digit(base13))
    rec14 = classify_and_validate_barcode(gtin14)
    assert rec14 is not None and rec14.barcode_type == "GTIN-14" and rec14.checksum_valid


def test_internal_supermarket_sku_never_treated_as_gtin() -> None:
    # Silpo internal externalProductId (6 digits) must never be promoted to EAN/GTIN
    assert classify_and_validate_barcode("874616", source_code="silpo") is None
    assert validate_gtin("874616") is False


def test_weighted_barcode_per_store_rules() -> None:
    cfg = Path(__file__).resolve().parent.parent / "config" / "weighted_barcodes.json"
    rules = json.loads(cfg.read_text(encoding="utf-8"))["rules"]

    # Construct valid Silpo weighted barcode: prefix 22 + PLU 12345 + weight 00450g + check digit
    payload = "221234500450"
    code = payload + str(compute_gtin_check_digit(payload))
    match = decode_weighted_barcode(code, rules, store_code="silpo")
    assert match is not None
    assert match.store_code == "silpo"
    assert match.plu_code == "12345"
    assert match.weight_grams == 450.0

    # Asking for ATB must not match Silpo prefix 22
    assert decode_weighted_barcode(code, rules, store_code="atb") is None

    # Disabled Varus prefix 28 must not match
    varus_payload = "281234500500"
    varus_code = varus_payload + str(compute_gtin_check_digit(varus_payload))
    assert decode_weighted_barcode(varus_code, rules, store_code="varus") is None
