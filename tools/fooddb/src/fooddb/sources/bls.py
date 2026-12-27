from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

from fooddb.models import (
    NutrientValue,
    ProductRecord,
    SourceInfo,
    SourceRecord,
    TrustStatus,
)
from fooddb.normalization.text import normalize_name
from fooddb.normalization.units import kcal_to_kj, parse_float_ua, sodium_mg_to_salt_g
from fooddb.sources.base import BaseSourceAdapter


class BlsReferenceAdapter(BaseSourceAdapter):
    """German Bundeslebensmittelschlüssel (BLS) 4.0 adapter (CC BY 4.0, Max Rubner-Institut).
    Reads converted JSONL/JSON records when supplied via local BLS 4.0 export."""

    source_info = SourceInfo(
        code="bls_4_0",
        name="Bundeslebensmittelschlüssel (BLS) 4.0",
        homepage_url="https://blsdb.de/",
        license_code="CC-BY-4.0",
        distribution_scope="public",
        default_trust_rank=5,
        notes="Max Rubner-Institut (2025) BLS 4.0 Open Data (CC BY 4.0, DOI: 10.25826/Data20251217-134202-0).",
    )
    enabled_by_default = False

    def discover(self, data_dir: Path, limit: int | None = None) -> list[str]:
        bls_dir = data_dir / "bls"
        if not bls_dir.exists():
            return []
        return [str(p) for p in sorted(bls_dir.glob("*.json*"))]

    def fetch(self, data_dir: Path, *, limit: int | None = None, resume: bool = True) -> list[Path]:
        return [Path(p) for p in self.discover(data_dir, limit=limit)]

    def parse(self, raw_paths: list[Path], *, limit: int | None = None) -> Iterator[ProductRecord]:
        fetched_at = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        yielded = 0
        for path in raw_paths:
            if not path.exists():
                continue
            docs: list[dict[str, Any]] = []
            text = path.read_text(encoding="utf-8").strip()
            if text.startswith("["):
                docs = json.loads(text)
            else:
                for line in text.splitlines():
                    if line.strip():
                        docs.append(json.loads(line))
            for doc in docs:
                code = str(doc.get("bls_code") or doc.get("code") or "").strip()
                name_en = normalize_name(str(doc.get("name_en") or ""))
                name_de = normalize_name(str(doc.get("name_de") or ""))
                name_uk = normalize_name(str(doc.get("name_uk") or "")) or None
                if not code or not (name_uk or name_en or name_de):
                    continue
                nutrients: dict[tuple[str, str], NutrientValue] = {}
                for k, unit in [
                    ("energy_kcal", "kcal"),
                    ("proteins", "g"),
                    ("fat", "g"),
                    ("saturated_fat", "g"),
                    ("carbohydrates", "g"),
                    ("sugars", "g"),
                    ("fiber", "g"),
                    ("sodium", "mg"),
                ]:
                    val = parse_float_ua(doc.get(k))
                    if val is not None:
                        nutrients[(k, "per_100g")] = NutrientValue(
                            nutrient_code=k,
                            value=val,
                            unit=unit,
                            basis="per_100g",
                            data_status=TrustStatus.REFERENCE.value,
                            source_code=self.source_info.code,
                            verified_at=fetched_at,
                            trust_rank=self.source_info.default_trust_rank,
                        )
                if ("energy_kcal", "per_100g") in nutrients:
                    kcal_val = nutrients[("energy_kcal", "per_100g")].value
                    if kcal_val is not None:
                        nutrients[("energy_kj", "per_100g")] = NutrientValue(
                            nutrient_code="energy_kj",
                            value=kcal_to_kj(kcal_val),
                            unit="kJ",
                            basis="per_100g",
                            data_status=TrustStatus.CALCULATED.value,
                            source_code=self.source_info.code,
                            verified_at=fetched_at,
                            trust_rank=self.source_info.default_trust_rank,
                        )
                if ("sodium", "per_100g") in nutrients:
                    sod_val = nutrients[("sodium", "per_100g")].value
                    if sod_val is not None:
                        nutrients[("salt", "per_100g")] = NutrientValue(
                            nutrient_code="salt",
                            value=sodium_mg_to_salt_g(sod_val),
                            unit="g",
                            basis="per_100g",
                            data_status=TrustStatus.CALCULATED.value,
                            source_code=self.source_info.code,
                            verified_at=fetched_at,
                            trust_rank=self.source_info.default_trust_rank,
                        )
                yield ProductRecord(
                    slug=f"bls-{code.lower()}",
                    product_kind="basic",
                    name_uk=name_uk,
                    name_orig=name_en or name_de,
                    lang_orig="en" if name_en else "de",
                    default_basis="per_100g",
                    trust_status=TrustStatus.REFERENCE.value,
                    trust_rank=self.source_info.default_trust_rank,
                    ua_relevance_score=4.0,
                    verified_at=fetched_at,
                    nutrients=nutrients,
                    primary_source_code=self.source_info.code,
                    source_records=[
                        SourceRecord(
                            source_code=self.source_info.code,
                            external_id=code,
                            source_url="https://blsdb.de/",
                            fetched_at=fetched_at,
                        )
                    ],
                )
                yielded += 1
                if limit is not None and yielded >= limit:
                    return
