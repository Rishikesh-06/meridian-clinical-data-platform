"""Scientific laboratory unit normalization and anomaly flagging (Phase 4).

Guiding principle: NEVER invent or guess unit conversions.
- Map exact 1:1 UCUM synonyms only (ALT/AST/ALP: [iU]/L -> U/L; eGFR 33914-3:
  mL/min -> mL/min/{1.73_m2} where source description explicitly states '/1.73 sq M.predicted').
- Convert HbA1c (4548-4) from IFCC mmol/mol to NGSP % using the official
  IFCC-to-NGSP Master Equation (Hoelzel et al., Clin Chem 2004):
      HbA1c (%) = 0.09148 * HbA1c (mmol/mol) + 2.152
  Reject any other incompatible HbA1c unit (e.g., mg/dL, g/dL, blank) as UNEXPECTED_LAB_UNIT.
- Globulin (10834-0) labelled 'g/L' with values in ~2.0-3.5 (which physiologically
  matches g/dL, NOT g/L): PRESERVE raw value and raw unit untouched, and flag as
  FLAGGED_SUSPECTED_MISLABEL / POTENTIAL_MISLABELED_UNIT.
- Literal string 'null' (case-insensitive) in UNITS -> SQL NULL (MISSING_SENTINEL_NULL).
"""

from __future__ import annotations

from dataclasses import dataclass

# Official IFCC mmol/mol -> NGSP % Master Equation constants (Hoelzel et al. 2004)
IFCC_TO_NGSP_SLOPE: float = 0.09148
IFCC_TO_NGSP_INTERCEPT: float = 2.152

# Exact 1:1 synonym mappings (no numeric scaling)
SYNONYM_UNIT_MAP: dict[tuple[str, str], str] = {
    ("1742-6", "[iU]/L"): "U/L",              # ALT
    ("1920-8", "[iU]/L"): "U/L",              # AST
    ("6768-6", "[iU]/L"): "U/L",              # Alkaline Phosphatase
    ("33914-3", "mL/min"): "mL/min/{1.73_m2}",  # eGFR (desc confirms /1.73 sq M.predicted)
}

# Codes with known suspected mislabeled source units (preserve untouched + flag!)
SUSPECTED_MISLABELED_UNITS: frozenset[tuple[str, str]] = frozenset(
    {
        ("10834-0", "g/L"),  # Globulin: values 2.0-3.5 match g/dL scale, not g/L
    }
)


@dataclass(frozen=True)
class NormalizedLabResult:
    value_numeric_norm: float | None
    unit_raw_clean: str | None
    unit_normalized: str | None
    unit_status: str
    data_quality_flag: str
    rejected: bool = False
    reject_reason: str = ""
    reject_rule_id: str = ""
    detail_safe: str = ""


def ifcc_mmol_mol_to_ngsp_percent(mmol_mol: float) -> float:
    """Convert HbA1c from IFCC (mmol/mol) to NGSP (%) via the official master equation."""
    return round(IFCC_TO_NGSP_SLOPE * mmol_mol + IFCC_TO_NGSP_INTERCEPT, 6)


def normalize_lab_observation(
    code: str,
    obs_type: str,
    value_raw: str | None,
    unit_raw: str | None,
) -> NormalizedLabResult:
    """Normalize a single observation's numeric value and unit safely.

    This pure function is unit-tested directly and mirrored in vectorized DuckDB SQL
    in pipeline.py (verified to agree 100%).
    """
    code_s = (code or "").strip()
    type_s = (obs_type or "").strip().lower()
    raw_u = (unit_raw or "").strip()
    raw_v = (value_raw or "").strip()

    # Numeric parse when TYPE == 'numeric'
    val_num: float | None = None
    if type_s == "numeric":
        if raw_v == "":
            return NormalizedLabResult(
                None, raw_u or None, None, "MISSING_VALUE", "NONE",
                rejected=True, reject_reason="MISSING_NUMERIC_VALUE",
                reject_rule_id="NULL-07", detail_safe=f"code={code_s}",
            )
        try:
            import math
            parsed = float(raw_v)
            if not math.isfinite(parsed):
                raise ValueError("non-finite")
            val_num = parsed
        except ValueError:
            return NormalizedLabResult(
                None, raw_u or None, None, "INVALID_VALUE", "NONE",
                rejected=True, reject_reason="INVALID_NUMERIC_VALUE",
                reject_rule_id="NULL-08", detail_safe=f"code={code_s}",
            )

    # Literal 'null' sentinel (e.g. Cause of Death 69453-9)
    if raw_u.lower() == "null":
        return NormalizedLabResult(
            value_numeric_norm=val_num,
            unit_raw_clean=None,
            unit_normalized=None,
            unit_status="MISSING_SENTINEL_NULL",
            data_quality_flag="NONE",
        )

    # Special strict validation & defensible IFCC conversion for HbA1c (4548-4)
    if code_s == "4548-4":
        if raw_u == "%":
            return NormalizedLabResult(
                value_numeric_norm=val_num,
                unit_raw_clean="%",
                unit_normalized="%",
                unit_status="CANONICAL",
                data_quality_flag="NONE",
            )
        if raw_u.lower() == "mmol/mol" and val_num is not None:
            converted = ifcc_mmol_mol_to_ngsp_percent(val_num)
            return NormalizedLabResult(
                value_numeric_norm=converted,
                unit_raw_clean=raw_u,
                unit_normalized="%",
                unit_status="CONVERTED_IFCC_TO_NGSP",
                data_quality_flag="NONE",
            )
        return NormalizedLabResult(
            value_numeric_norm=None,
            unit_raw_clean=raw_u or None,
            unit_normalized=None,
            unit_status="UNEXPECTED_UNIT",
            data_quality_flag="NONE",
            rejected=True,
            reject_reason="UNEXPECTED_LAB_UNIT",
            reject_rule_id="UNIT-06",
            detail_safe=f"code=4548-4,unexpected_unit={raw_u or 'EMPTY'}",
        )

    # Blank units
    if raw_u == "":
        if type_s == "text":
            return NormalizedLabResult(
                value_numeric_norm=None,
                unit_raw_clean=None,
                unit_normalized=None,
                unit_status="NOT_APPLICABLE_TEXT",
                data_quality_flag="NONE",
            )
        return NormalizedLabResult(
            value_numeric_norm=val_num,
            unit_raw_clean=None,
            unit_normalized=None,
            unit_status="MISSING_UNIT_NUMERIC",
            data_quality_flag="MISSING_UNIT_NUMERIC",
        )

    # Suspected mislabeled units (preserve raw value & unit untouched + flag!)
    if (code_s, raw_u) in SUSPECTED_MISLABELED_UNITS:
        return NormalizedLabResult(
            value_numeric_norm=val_num,
            unit_raw_clean=raw_u,
            unit_normalized=raw_u,
            unit_status="FLAGGED_SUSPECTED_MISLABEL",
            data_quality_flag="POTENTIAL_MISLABELED_UNIT",
        )

    # Exact 1:1 synonym mappings (no numeric scaling)
    if (code_s, raw_u) in SYNONYM_UNIT_MAP:
        return NormalizedLabResult(
            value_numeric_norm=val_num,
            unit_raw_clean=raw_u,
            unit_normalized=SYNONYM_UNIT_MAP[(code_s, raw_u)],
            unit_status="SYNONYM_MAPPED",
            data_quality_flag="NONE",
        )

    # Default: preserve canonical source unit verbatim
    return NormalizedLabResult(
        value_numeric_norm=val_num,
        unit_raw_clean=raw_u,
        unit_normalized=raw_u,
        unit_status="CANONICAL",
        data_quality_flag="NONE",
    )
