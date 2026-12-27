"""Unit tests for Phase 4 normalization (all 10 required test areas)."""

from __future__ import annotations

import csv
import json
from datetime import date, datetime, timezone
from pathlib import Path

import duckdb
import pytest

from src.config import TABLE_SCHEMAS
from src.ingestion.loader import run_ingestion
from src.normalization.dates import (
    classify_post_death_flag,
    compute_exact_age_years,
    parse_literal_date,
    parse_utc_timestamp,
)
from src.normalization.drugs import (
    contains_ingredient,
    extract_drug_components,
    normalize_drug_name,
)
from src.normalization.pipeline import run_normalization
from src.normalization.units import (
    ifcc_mmol_mol_to_ngsp_percent,
    normalize_lab_observation,
)

REF_DATE = date(2026, 12, 27)


def _write_csv(path: Path, header: list[str], rows: list[list[str]]) -> None:
    with path.open("w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(header)
        w.writerows(rows)


def _make_patient(pid: str, birth: str = "1980-05-10", death: str = "") -> list[str]:
    return [
        pid, birth, death, "000-00-0099", "D999", "P999", "Mr.", "Synth", "User",
        "", "", "M", "white", "nonhispanic", "M", "CityX", "1 Main", "TownX",
        "Massachusetts", "CountyX", "01001", "42.0", "-71.0", "100.0", "50.0",
    ]


# 1. Date parsing
def test_date_parsing_literal_calendar_date_and_timestamp() -> None:
    assert parse_literal_date("2020-05-01") == date(2020, 5, 1)
    # Must preserve literal calendar date with ZERO timezone shift
    assert parse_literal_date("2020-05-01T23:59:59Z") == date(2020, 5, 1)
    assert parse_literal_date("2020-05-02T00:01:00Z") == date(2020, 5, 2)
    assert parse_literal_date("") is None
    assert parse_literal_date(None) is None

    ts = parse_utc_timestamp("2020-05-01T23:59:59Z")
    assert ts == datetime(2020, 5, 1, 23, 59, 59, tzinfo=timezone.utc)
    assert parse_utc_timestamp("2020-05-01") is None

    with pytest.raises(ValueError):
        parse_literal_date("2021-02-30")
    with pytest.raises(ValueError):
        parse_literal_date("05/01/2020")


# 2. Leap-year and calendar-date age handling + post-death classification
def test_leap_year_exact_age_and_post_death_flags() -> None:
    # Born on leap day 2000-02-29
    assert compute_exact_age_years(date(2000, 2, 29), date(2018, 2, 28)) == 17
    assert compute_exact_age_years(date(2000, 2, 29), date(2018, 3, 1)) == 18
    # Regular birthday boundary
    assert compute_exact_age_years(date(2000, 6, 15), date(2018, 6, 14)) == 17
    assert compute_exact_age_years(date(2000, 6, 15), date(2018, 6, 15)) == 18

    with pytest.raises(ValueError):
        compute_exact_age_years(date(2020, 1, 2), date(2020, 1, 1))

    assert classify_post_death_flag(date(2020, 5, 1), date(2020, 5, 1)) == "NONE"
    assert classify_post_death_flag(date(2020, 5, 2), date(2020, 5, 1)) == "POST_DEATH_TIMEZONE_BOUNDARY"
    assert classify_post_death_flag(date(2020, 5, 10), date(2020, 5, 1)) == "POST_DEATH_CLINICAL"
    assert classify_post_death_flag(date(2020, 5, 10), date(2020, 5, 1), code="69453-9") == "POST_DEATH_EXPECTED"
    assert classify_post_death_flag(date(2020, 5, 10), date(2020, 5, 1), code="DALY") == "POST_DEATH_EXPECTED"


# 3. Generic drug mapping
def test_generic_drug_mapping_handles_casing_brands_salts_and_typos() -> None:
    d_met = normalize_drug_name("24 HR Metformin hydrochloride 500 MG Extended Release Oral Tablet")
    assert d_met.generic_name == "metformin"
    assert d_met.mapping_source == "RULE_PARSED"

    # Casing normalization
    a = normalize_drug_name("1 ML medroxyPROGESTERone acetate 150 MG/ML Injection")
    b = normalize_drug_name("1 ML medroxyprogesterone acetate 150 MG/ML Injection")
    assert a.generic_name == b.generic_name == "medroxyprogesterone"

    # Bracketed brand removal & NDA prefix
    assert normalize_drug_name("1 ML Epoetin Alfa 4000 UNT/ML Injection [Epogen]").generic_name == "epoetin alfa"
    assert normalize_drug_name("Carbamazepine[Tegretol]").generic_name == "carbamazepine"
    assert normalize_drug_name("NDA020503 200 ACTUAT Albuterol 0.09 MG/ACTUAT Metered Dose Inhaler").generic_name == "albuterol"

    # Parenthetical generic
    pulm = normalize_drug_name("Pulmozyme (Dornase Alfa)")
    assert pulm.generic_name == "dornase alfa"
    assert pulm.mapping_source == "PARENTHETICAL_GENERIC"

    # Salt must NOT eat 'sodium' from 'Sodium Chloride'
    assert normalize_drug_name("Sodium Chloride 9 MG/ML Injectable Solution").generic_name == "sodium chloride"
    # Raw Synthea typo 'hydrocholoride' handled cleanly
    assert normalize_drug_name("3 ML Amiodarone hydrocholoride 50 MG/ML Prefilled Syringe").generic_name == "amiodarone"
    # Vitamin B12 preserves '12'
    assert normalize_drug_name("Vitamin B 12 5 MG/ML Injectable Solution").generic_name == "vitamin b12"
    # Verified brand-only product
    mirena = normalize_drug_name("Mirena 52 MG Intrauterine System")
    assert mirena.generic_name == "levonorgestrel"
    assert mirena.mapping_source == "VERIFIED_BRAND_MAP"


# 4. Combination drugs containing metformin & non-matching unrelated ingredients
def test_combination_drugs_metformin_exact_token_matching() -> None:
    combo1 = normalize_drug_name("Sitagliptin 50 MG / Metformin hydrochloride 500 MG Oral Tablet")
    assert combo1.generic_name == "sitagliptin / metformin"
    assert extract_drug_components(combo1.generic_name) == ("sitagliptin", "metformin")
    assert contains_ingredient(combo1.generic_name, "metformin") is True
    assert contains_ingredient(combo1.generic_name, "sitagliptin") is True

    combo2 = normalize_drug_name("24 HR Empagliflozin 12.5 MG / Metformin hydrochloride 1000 MG Extended Release Oral Tablet")
    assert contains_ingredient(combo2.generic_name, "metformin") is True

    combo_no_slash_ws = normalize_drug_name("Acetaminophen/Hydrocodone")
    assert combo_no_slash_ws.generic_name == "acetaminophen / hydrocodone"
    assert contains_ingredient(combo_no_slash_ws.generic_name, "metformin") is False

    # Unrelated drugs and deceptive substrings MUST NOT match 'metformin'
    assert contains_ingredient("methotrexate", "metformin") is False
    assert contains_ingredient("metformin-like-fake", "metformin") is False
    assert contains_ingredient("pseudometformin", "metformin") is False
    assert contains_ingredient("insulin human isophane / regular insulin human", "metformin") is False


# 5. HbA1c IFCC conversion and strict > 5.7% boundary checks
def test_hba1c_conversion_threshold_boundaries_and_invalid_units() -> None:
    r_eq = normalize_lab_observation("4548-4", "numeric", "5.7", "%")
    r_gt = normalize_lab_observation("4548-4", "numeric", "5.71", "%")
    assert r_eq.unit_status == "CANONICAL" and r_eq.value_numeric_norm == 5.7
    assert r_gt.unit_status == "CANONICAL" and r_gt.value_numeric_norm == 5.71
    assert (r_eq.value_numeric_norm > 5.7) is False
    assert (r_gt.value_numeric_norm > 5.7) is True

    # Official IFCC -> NGSP Master Equation: 0.09148 * mmol/mol + 2.152
    r_38 = normalize_lab_observation("4548-4", "numeric", "38", "mmol/mol")
    r_39 = normalize_lab_observation("4548-4", "numeric", "39", "mmol/mol")
    assert r_38.unit_status == "CONVERTED_IFCC_TO_NGSP"
    assert r_38.unit_normalized == "%"
    assert r_38.value_numeric_norm == ifcc_mmol_mol_to_ngsp_percent(38)  # 5.62824 -> <= 5.7
    assert r_39.value_numeric_norm == ifcc_mmol_mol_to_ngsp_percent(39)  # 5.71972 -> > 5.7
    assert (r_38.value_numeric_norm > 5.7) is False
    assert (r_39.value_numeric_norm > 5.7) is True

    # Incompatible units MUST be rejected
    r_bad = normalize_lab_observation("4548-4", "numeric", "48", "mg/dL")
    assert r_bad.rejected is True
    assert r_bad.reject_reason == "UNEXPECTED_LAB_UNIT"

    r_empty = normalize_lab_observation("4548-4", "numeric", "6.2", "")
    assert r_empty.rejected is True
    assert r_empty.reject_reason == "UNEXPECTED_LAB_UNIT"


# 6. Globulin anomaly preservation (NO blind x10 / /10 scaling!)
def test_globulin_10834_0_suspected_mislabel_preserved_untouched() -> None:
    r = normalize_lab_observation("10834-0", "numeric", "2.7", "g/L")
    assert r.rejected is False
    assert r.value_numeric_norm == 2.7  # untouched!
    assert r.unit_raw_clean == "g/L"
    assert r.unit_normalized == "g/L"  # untouched!
    assert r.unit_status == "FLAGGED_SUSPECTED_MISLABEL"
    assert r.data_quality_flag == "POTENTIAL_MISLABELED_UNIT"

    r_ok = normalize_lab_observation("10834-0", "numeric", "3.3", "g/dL")
    assert r_ok.unit_status == "CANONICAL"
    assert r_ok.data_quality_flag == "NONE"

    # Unambiguous 1:1 synonyms map without scaling
    alt = normalize_lab_observation("1742-6", "numeric", "144.0", "[iU]/L")
    assert alt.unit_normalized == "U/L" and alt.value_numeric_norm == 144.0 and alt.unit_status == "SYNONYM_MAPPED"
    egfr = normalize_lab_observation("33914-3", "numeric", "71.0", "mL/min")
    assert egfr.unit_normalized == "mL/min/{1.73_m2}" and egfr.unit_status == "SYNONYM_MAPPED"


# 7. Literal 'null' handling vs legitimate text values
def test_literal_null_sentinel_converted_without_corrupting_text_values() -> None:
    r_null = normalize_lab_observation("69453-9", "text", "Diabetes mellitus", "null")
    assert r_null.unit_raw_clean is None
    assert r_null.unit_normalized is None
    assert r_null.unit_status == "MISSING_SENTINEL_NULL"

    r_text = normalize_lab_observation("72166-2", "text", "Never smoker", "")
    assert r_text.unit_normalized is None
    assert r_text.unit_status == "NOT_APPLICABLE_TEXT"


# 8. Missing laboratory values & missing numeric units
def test_missing_laboratory_values_and_units() -> None:
    r_miss = normalize_lab_observation("2339-0", "numeric", "", "mg/dL")
    assert r_miss.rejected is True
    assert r_miss.reject_reason == "MISSING_NUMERIC_VALUE"

    r_no_unit = normalize_lab_observation("2339-0", "numeric", "95.0", "")
    assert r_no_unit.rejected is False
    assert r_no_unit.unit_status == "MISSING_UNIT_NUMERIC"
    assert r_no_unit.data_quality_flag == "MISSING_UNIT_NUMERIC"


# 9 & 10. End-to-end synthetic pipeline: duplicates, HbA1c IFCC + bad unit, Globulin, literal 'null', reproducibility
def test_synthetic_pipeline_normalization_and_reproducibility(tmp_path: Path) -> None:
    data_dir = tmp_path / "data"
    out1 = tmp_path / "out1"
    out2 = tmp_path / "out2"
    data_dir.mkdir()

    _write_csv(data_dir / "patients.csv", list(TABLE_SCHEMAS["patients"].required_columns), [
        _make_patient("P1", birth="1980-01-01", death="2022-01-01"),
    ])
    _write_csv(data_dir / "conditions.csv", list(TABLE_SCHEMAS["conditions"].required_columns), [
        ["2020-01-01", "", "P1", "E1", "44054006", "Diabetes"],
    ])
    _write_csv(data_dir / "medications.csv", list(TABLE_SCHEMAS["medications"].required_columns), [
        ["2020-02-01T10:00:00Z", "", "P1", "PAY1", "E1", "999001", "Sitagliptin 50 MG / Metformin hydrochloride 500 MG Oral Tablet", "10", "5", "1", "10", "44054006", "Diabetes"],
        # Non-exact overlap (different cost) -> MUST survive Phase 3 & Phase 4
        ["2020-02-01T10:00:00Z", "", "P1", "PAY1", "E1", "999001", "Sitagliptin 50 MG / Metformin hydrochloride 500 MG Oral Tablet", "12", "6", "1", "12", "44054006", "Diabetes"],
        # Post-death +1 day -> retained & flagged
        ["2022-01-02T01:00:00Z", "", "P1", "PAY1", "E2", "860975", "24 HR Metformin hydrochloride 500 MG Extended Release Oral Tablet", "10", "5", "1", "10", "44054006", "Diabetes"],
    ])
    _write_csv(data_dir / "observations.csv", list(TABLE_SCHEMAS["observations"].required_columns), [
        ["2020-03-01T10:00:00Z", "P1", "E1", "4548-4", "HbA1c", "39", "mmol/mol", "numeric"],  # converted -> 5.71972%
        ["2020-03-01T10:00:00Z", "P1", "E1", "4548-4", "HbA1c", "39", "mmol/mol", "numeric"],  # EXACT_DUPLICATE (dropped in P3)
        ["2020-03-02T10:00:00Z", "P1", "E1", "4548-4", "HbA1c", "48", "mg/dL", "numeric"],     # rejected in P4 UNEXPECTED_LAB_UNIT
        ["2020-03-03T10:00:00Z", "P1", "E1", "10834-0", "Globulin", "2.7", "g/L", "numeric"],  # flagged, untouched
        ["2022-01-01T12:00:00Z", "P1", "E2", "69453-9", "Cause of Death", "Diabetes", "null", "text"],  # literal 'null' -> NULL
    ])

    run_ingestion(data_dir=data_dir, output_dir=out1, reference_date=REF_DATE)
    s1 = run_normalization(output_dir=out1)
    assert s1.tables_reconciled is True

    run_ingestion(data_dir=data_dir, output_dir=out2, reference_date=REF_DATE)
    s2 = run_normalization(output_dir=out2)
    assert s1.counts == s2.counts

    r1 = json.loads((out1 / "reports" / "data_quality_report.json").read_text(encoding="utf-8"))
    r2 = json.loads((out2 / "reports" / "data_quality_report.json").read_text(encoding="utf-8"))
    assert r1["drug_normalization"] == r2["drug_normalization"]
    assert r1["laboratory_normalization"] == r2["laboratory_normalization"]
    assert r1["duplicates_summary"]["preserved_non_exact_medication_key_overlaps"] == 1
    assert r1["laboratory_normalization"]["hba1c_4548_4"]["converted_ifcc_mmol_mol_rows"] == 1
    assert r1["laboratory_normalization"]["hba1c_4548_4"]["rows_strictly_gt_5_7"] == 1
    assert r1["missing_values"]["observations"]["literal_null_sentinel_converted"] == 1

    # Inspect private normalized DB directly
    con = duckdb.connect(str(out1 / "private" / "normalized.duckdb"), read_only=True)
    obs_rej = con.execute("SELECT reason_code, detail_safe FROM normalization_rejected_rows").fetchall()
    glob_val, glob_u, glob_flag = con.execute(
        "SELECT value_numeric, unit_normalized, data_quality_flag FROM norm_observations WHERE code = '10834-0'"
    ).fetchone()
    null_u = con.execute(
        "SELECT unit_normalized, unit_status FROM norm_observations WHERE code = '69453-9'"
    ).fetchone()
    pd_flag = con.execute(
        "SELECT count(*) FROM norm_medications WHERE data_quality_flag = 'POST_DEATH_TIMEZONE_BOUNDARY'"
    ).fetchone()[0]
    con.close()

    assert obs_rej == [("UNEXPECTED_LAB_UNIT", "code=4548-4,unexpected_unit=mg/dL")]
    assert glob_val == 2.7 and glob_u == "g/L" and glob_flag == "POTENTIAL_MISLABELED_UNIT"
    assert null_u == (None, "MISSING_SENTINEL_NULL")
    assert pd_flag == 1
