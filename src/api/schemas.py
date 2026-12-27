"""Strict Pydantic v2 request/response schemas for the Clinical Research API."""

from __future__ import annotations

import re
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

SAFE_CODE_RE = re.compile(r"^[A-Za-z0-9._-]{1,32}$")
SAFE_DRUG_RE = re.compile(r"^[a-z0-9 /()-]{1,64}$")

EXPECTED_LAB_UNITS: dict[str, str] = {
    "4548-4": "%",
    "2339-0": "mg/dL",
    "2345-7": "mg/dL",
    "2093-3": "mg/dL",
    "2571-8": "mg/dL",
    "2085-9": "mg/dL",
    "18262-6": "mg/dL",
    "33914-3": "mL/min/{1.73_m2}",
    "29463-7": "kg",
    "8302-2": "cm",
    "39156-5": "kg/m2",
}

LabOperator = Literal[">", ">=", "<", "<=", "="]
GroupByDimension = Literal[
    "none",
    "gender",
    "age_band_at_cutoff",
    "ethnicity",
    "race_group",
]


class AggregateQueryRequest(BaseModel):
    """Strict allow-listed aggregate query request (extra fields forbidden)."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    diagnosis_code: str | None = Field(default=None, max_length=32)
    drug_generic_name: str | None = Field(default=None, max_length=64)
    lab_code: str | None = Field(default=None, max_length=32)
    lab_operator: LabOperator | None = None
    lab_value: float | None = Field(default=None, ge=-1000.0, le=100000.0)
    lab_unit: str | None = Field(default=None, max_length=32)
    group_by: GroupByDimension = "none"

    @field_validator("diagnosis_code")
    @classmethod
    def _validate_dx_code(cls, v: str | None) -> str | None:
        if v is None or v == "":
            return None
        if not SAFE_CODE_RE.fullmatch(v):
            raise ValueError("Invalid diagnosis_code format.")
        return v

    @field_validator("lab_code")
    @classmethod
    def _validate_lab_code(cls, v: str | None) -> str | None:
        if v is None or v == "":
            return None
        if not SAFE_CODE_RE.fullmatch(v):
            raise ValueError("Invalid lab_code format.")
        return v

    @field_validator("drug_generic_name")
    @classmethod
    def _validate_drug(cls, v: str | None) -> str | None:
        if v is None or v == "":
            return None
        low = v.lower()
        if not SAFE_DRUG_RE.fullmatch(low):
            raise ValueError("Invalid drug_generic_name format.")
        return low

    @model_validator(mode="after")
    def _validate_coherence(self) -> "AggregateQueryRequest":
        if not any([self.diagnosis_code, self.drug_generic_name, self.lab_code]):
            raise ValueError(
                "At least one filter (diagnosis_code, drug_generic_name, or lab_code) is required."
            )
        if self.lab_code is not None:
            if self.lab_operator is None or self.lab_value is None:
                raise ValueError(
                    "lab_operator and lab_value are required when lab_code is provided."
                )
            expected_unit = EXPECTED_LAB_UNITS.get(self.lab_code)
            if expected_unit is not None and self.lab_unit is not None:
                if self.lab_unit != expected_unit:
                    raise ValueError(
                        f"Incompatible unit '{self.lab_unit}' for lab_code '{self.lab_code}'. "
                        f"Expected '{expected_unit}'."
                    )
        else:
            if any(x is not None for x in (self.lab_operator, self.lab_value, self.lab_unit)):
                raise ValueError("lab_operator, lab_value, and lab_unit require lab_code.")
        return self


class GroupedBucket(BaseModel):
    group: str
    count: int | None
    suppressed: bool
    suppression_type: Literal["PRIMARY", "COMPLEMENTARY"] | None = None


class AggregateQueryResponse(BaseModel):
    suppressed: bool
    count: int | None = None
    reason: str | None = None
    message: str | None = None
    group_by: GroupByDimension = "none"
    groups: list[GroupedBucket] | None = None
    complementary_suppression_applied: bool = False
    k_threshold: int = 10
    query_echo: dict[str, Any]
