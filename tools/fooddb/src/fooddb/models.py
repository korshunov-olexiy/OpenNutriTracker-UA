from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any


class TrustStatus(str, Enum):
    VERIFIED_LABEL = "verified_label"
    MANUFACTURER = "manufacturer"
    REFERENCE = "reference"
    CALCULATED = "calculated"
    ESTIMATED = "estimated"
    NEEDS_REVIEW = "needs_review"
    CONFLICTING = "conflicting"
    NO_INFO = "no_info"
    UNVERIFIED = "unverified"


TRUST_PRIORITY: dict[str, int] = {
    TrustStatus.VERIFIED_LABEL.value: 1,
    TrustStatus.MANUFACTURER.value: 2,
    "off_verified": 3,
    "retailer_verified": 4,
    TrustStatus.REFERENCE.value: 5,
    TrustStatus.CALCULATED.value: 5,
    TrustStatus.UNVERIFIED.value: 6,
    TrustStatus.ESTIMATED.value: 7,
    TrustStatus.NEEDS_REVIEW.value: 7,
    TrustStatus.CONFLICTING.value: 6,
    TrustStatus.NO_INFO.value: 8,
}


@dataclass(frozen=True)
class LicenseInfo:
    code: str
    name: str
    spdx_id: str | None
    url: str | None
    redistribution_allowed: bool
    attribution_text: str


@dataclass(frozen=True)
class SourceInfo:
    code: str
    name: str
    homepage_url: str | None
    license_code: str
    distribution_scope: str  # "public" | "local_only"
    default_trust_rank: int
    notes: str = ""


@dataclass
class BarcodeRecord:
    barcode: str
    barcode_type: str  # EAN-13, EAN-8, UPC-A, UPC-E, GTIN-14, INTERNAL
    checksum_valid: bool
    is_primary: bool = True
    source_code: str = ""


@dataclass
class NutrientValue:
    nutrient_code: str
    value: float | None  # NULL != 0!
    unit: str  # kcal, kJ, g, mg, ug
    basis: str = "per_100g"  # per_100g, per_100ml, per_serving
    data_status: str = TrustStatus.UNVERIFIED.value
    source_code: str = ""
    verified_at: str | None = None
    trust_rank: int = 6


@dataclass
class PortionRecord:
    label_uk: str
    label_en: str | None = None
    unit_type: str = "serving"
    quantity: float = 1.0
    gram_weight: float | None = None
    ml_volume: float | None = None
    is_default: bool = False
    source_code: str = ""


@dataclass
class SourceRecord:
    source_code: str
    external_id: str
    source_url: str | None = None
    fetched_at: str = ""
    payload_hash: str | None = None
    conflict_flags: list[str] = field(default_factory=list)
    raw_summary: dict[str, Any] = field(default_factory=dict)


@dataclass
class RecipeIngredientSpec:
    ingredient_slug: str
    ingredient_name_uk: str
    gross_weight_g: float
    edible_portion_factor: float = 1.0
    state: str = "raw"


@dataclass
class RecipeMetadata:
    dish_category: str
    default_servings: float
    raw_total_weight_g: float
    cooked_yield_weight_g: float
    yield_factor: float
    cookware_tare_g: float | None = None
    notes_uk: str = ""
    ingredients: list[RecipeIngredientSpec] = field(default_factory=list)
    variants: list[dict[str, str]] = field(default_factory=list)


@dataclass
class ProductRecord:
    slug: str
    product_kind: str  # packaged, basic, recipe
    name_uk: str | None
    name_orig: str | None = None
    lang_orig: str = "en"
    aliases: list[tuple[str, str]] = field(default_factory=list)  # (alias, alias_type)
    brand: str | None = None
    manufacturer: str | None = None
    categories: list[tuple[str, str, str | None]] = field(default_factory=list)  # (slug, name_uk, name_en)
    country_of_origin: str | None = None
    countries_sold: list[str] = field(default_factory=list)
    net_weight_g: float | None = None
    net_volume_ml: float | None = None
    density_g_per_ml: float | None = None
    default_basis: str = "per_100g"
    preparation_state: str = "unknown"
    fat_percent: float | None = None
    trust_status: str = TrustStatus.UNVERIFIED.value
    trust_rank: int = 6
    ua_relevance_score: float = 0.0
    verified_at: str | None = None
    barcodes: list[BarcodeRecord] = field(default_factory=list)
    nutrients: dict[tuple[str, str], NutrientValue] = field(default_factory=dict)  # (nutrient_code, basis)
    ingredients_text_uk: str | None = None
    ingredients_text_orig: str | None = None
    allergens_contains: list[str] = field(default_factory=list)
    allergens_may_contain: list[str] = field(default_factory=list)
    additives: list[str] = field(default_factory=list)
    portions: list[PortionRecord] = field(default_factory=list)
    images: list[dict[str, str | None]] = field(default_factory=list)
    source_records: list[SourceRecord] = field(default_factory=list)
    primary_source_code: str = ""
    recipe: RecipeMetadata | None = None
    rejection_reasons: list[str] = field(default_factory=list)
    conflict_notes: list[str] = field(default_factory=list)

    def display_name(self) -> str:
        return self.name_uk or self.name_orig or self.slug
