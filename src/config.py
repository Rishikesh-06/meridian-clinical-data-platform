"""Central configuration, schema contracts, and privacy/data-minimization constants.

This module contains NO patient identifiers and NO hardcoded research answers.
All dataset-specific facts are computed dynamically at runtime.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_DATA_DIR = PROJECT_ROOT / "dataset"
DEFAULT_OUTPUT_DIR = PROJECT_ROOT / "output"
DEFAULT_SECRET_KEY_PATH = PROJECT_ROOT / ".secrets" / "hmac_key"

# Privacy thresholds & pseudonymization settings (Phase 5 & Phase 7 use these)
MIN_CELL_COUNT: int = 10
HMAC_DIGEST_HEX_LEN: int = 64  # Full 256-bit HMAC-SHA256 hex digest (no truncation)

# Target research question medical codes (from specification PDF)
DIABETES_SNOMED_CODE: str = "44054006"
DIABETES_DESCRIPTION_LOWER: str = "diabetes"
HBA1C_LOINC_CODE: str = "4548-4"
HBA1C_EXPECTED_UNIT: str = "%"
HBA1C_THRESHOLD_EXCLUSIVE: float = 5.7
MIN_ADULT_AGE_YEARS: int = 18

# Default historical reference date only when user does not supply --reference-date.
# Passing --reference-date explicitly guarantees reproducible runs across calendar days.
DEFAULT_REFERENCE_DATE: date | None = None

# Exact financial columns excluded from researcher-facing database (Phase 2 Final Decision #2)
EXCLUDED_RESEARCH_MED_COST_COLUMNS: tuple[str, ...] = (
    "BASE_COST",
    "PAYER_COVERAGE",
    "TOTALCOST",
)

# Direct & high-risk quasi-identifier columns forbidden in researcher-facing outputs & logs
FORBIDDEN_RESEARCH_PATIENT_COLUMNS: tuple[str, ...] = (
    "Id",
    "SSN",
    "DRIVERS",
    "PASSPORT",
    "PREFIX",
    "FIRST",
    "LAST",
    "SUFFIX",
    "MAIDEN",
    "ADDRESS",
    "CITY",
    "COUNTY",
    "ZIP",
    "LAT",
    "LON",
    "BIRTHPLACE",
    "BIRTHDATE",
    "DEATHDATE",
    "HEALTHCARE_EXPENSES",
    "HEALTHCARE_COVERAGE",
)

# Keys stripped from structured logs to prevent accidental PII exposure
LOG_BLOCKED_KEYS: frozenset[str] = frozenset(
    k.lower() for k in (*FORBIDDEN_RESEARCH_PATIENT_COLUMNS, "patient", "raw_id", "hmac_key", "secret")
)


@dataclass(frozen=True)
class TableSchema:
    """Required schema contract for a source CSV file."""

    name: str
    filename: str
    required_columns: tuple[str, ...]
    date_columns: tuple[str, ...]
    timestamp_columns: tuple[str, ...]
    patient_id_column: str


TABLE_SCHEMAS: dict[str, TableSchema] = {
    "patients": TableSchema(
        name="patients",
        filename="patients.csv",
        required_columns=(
            "Id",
            "BIRTHDATE",
            "DEATHDATE",
            "SSN",
            "DRIVERS",
            "PASSPORT",
            "PREFIX",
            "FIRST",
            "LAST",
            "SUFFIX",
            "MAIDEN",
            "MARITAL",
            "RACE",
            "ETHNICITY",
            "GENDER",
            "BIRTHPLACE",
            "ADDRESS",
            "CITY",
            "STATE",
            "COUNTY",
            "ZIP",
            "LAT",
            "LON",
            "HEALTHCARE_EXPENSES",
            "HEALTHCARE_COVERAGE",
        ),
        date_columns=("BIRTHDATE", "DEATHDATE"),
        timestamp_columns=(),
        patient_id_column="Id",
    ),
    "conditions": TableSchema(
        name="conditions",
        filename="conditions.csv",
        required_columns=(
            "START",
            "STOP",
            "PATIENT",
            "ENCOUNTER",
            "CODE",
            "DESCRIPTION",
        ),
        date_columns=("START", "STOP"),
        timestamp_columns=(),
        patient_id_column="PATIENT",
    ),
    "medications": TableSchema(
        name="medications",
        filename="medications.csv",
        required_columns=(
            "START",
            "STOP",
            "PATIENT",
            "PAYER",
            "ENCOUNTER",
            "CODE",
            "DESCRIPTION",
            "BASE_COST",
            "PAYER_COVERAGE",
            "DISPENSES",
            "TOTALCOST",
            "REASONCODE",
            "REASONDESCRIPTION",
        ),
        date_columns=(),
        timestamp_columns=("START", "STOP"),
        patient_id_column="PATIENT",
    ),
    "observations": TableSchema(
        name="observations",
        filename="observations.csv",
        required_columns=(
            "DATE",
            "PATIENT",
            "ENCOUNTER",
            "CODE",
            "DESCRIPTION",
            "VALUE",
            "UNITS",
            "TYPE",
        ),
        date_columns=(),
        timestamp_columns=("DATE",),
        patient_id_column="PATIENT",
    ),
}

INGESTION_ORDER: tuple[str, ...] = ("patients", "conditions", "medications", "observations")
