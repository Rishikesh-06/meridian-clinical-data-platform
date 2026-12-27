"""De-identification helpers: exact calendar age math, banding, and race grouping."""

from __future__ import annotations

from datetime import date

from src.config import (
    EXCLUDED_RESEARCH_MED_COST_COLUMNS,
    FORBIDDEN_RESEARCH_PATIENT_COLUMNS,
)

# Columns intentionally excluded from clinical_research.duckdb (safe to list in reports)
DROPPED_PATIENT_COLUMNS: tuple[str, ...] = FORBIDDEN_RESEARCH_PATIENT_COLUMNS
DROPPED_MEDICATION_COLUMNS: tuple[str, ...] = EXCLUDED_RESEARCH_MED_COST_COLUMNS


def exact_age_years(birth_date: date, as_of_date: date) -> int:
    """Compute exact completed calendar years between birth_date and as_of_date.

    Matches docs/DATA_PROCESSING_RULES.md RQ-01 formula so leap years never cause
    a +/-1 day error on a patient's 18th birthday.
    """
    return (
        as_of_date.year
        - birth_date.year
        - (1 if (as_of_date.month, as_of_date.day) < (birth_date.month, birth_date.day) else 0)
    )


def age_band(age_years: int) -> str:
    """Map exact completed age in years into coarse privacy-safe bands."""
    if age_years < 0:
        raise ValueError(f"Negative age computed: {age_years}")
    if age_years < 18:
        return "0-17"
    if age_years < 30:
        return "18-29"
    if age_years < 40:
        return "30-39"
    if age_years < 50:
        return "40-49"
    if age_years < 60:
        return "50-59"
    if age_years < 70:
        return "60-69"
    if age_years < 80:
        return "70-79"
    return "80+"


def group_race(raw_race: str | None) -> str:
    """Group rare race categories ('native', 'other') into 'other_or_native'."""
    val = (raw_race or "").strip().lower()
    if val in ("", "unknown"):
        return "unknown"
    if val in ("native", "other"):
        return "other_or_native"
    return val


def expense_band(amount: float | None) -> str:
    """Coarse healthcare expense bucket to eliminate unique float fingerprinting."""
    if amount is None:
        return "unknown"
    if amount < 10_000:
        return "<10k"
    if amount < 50_000:
        return "10k-50k"
    if amount < 100_000:
        return "50k-100k"
    if amount < 250_000:
        return "100k-250k"
    if amount < 500_000:
        return "250k-500k"
    if amount < 1_000_000:
        return "500k-1m"
    return "1m+"


def coverage_band(amount: float | None) -> str:
    """Coarse healthcare coverage bucket to eliminate float fingerprinting."""
    if amount is None:
        return "unknown"
    if amount == 0:
        return "0"
    if amount < 5_000:
        return "<5k"
    if amount < 25_000:
        return "5k-25k"
    if amount < 100_000:
        return "25k-100k"
    if amount < 250_000:
        return "100k-250k"
    return "250k+"
