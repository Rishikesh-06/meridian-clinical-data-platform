"""Unit tests for Phase 3 ingestion and validation (synthetic data only)."""

from __future__ import annotations

import csv
import json
from datetime import date
from pathlib import Path

import duckdb
import pytest

from src.config import TABLE_SCHEMAS
from src.ingestion.audit_ledger import IngestionError
from src.ingestion.loader import run_ingestion

REF_DATE = date(2026, 12, 27)


def _write_csv(path: Path, header: list[str], rows: list[list[str]]) -> None:
    with path.open("w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(header)
        w.writerows(rows)


def _make_patient(pid: str, birth: str = "1980-05-10", death: str = "", exp: str = "1000.0", cov: str = "500.0") -> list[str]:
    return [
        pid, birth, death, "000-00-0001", "D1234", "P1234", "Mr.", "Test", "Patient",
        "", "", "M", "white", "nonhispanic", "M", "CityA", "123 St", "TownA",
        "Massachusetts", "CountyA", "01001", "42.0", "-71.0", exp, cov,
    ]


def _make_cond(start: str, stop: str, pid: str, code: str = "44054006", desc: str = "Diabetes", enc: str = "E1") -> list[str]:
    return [start, stop, pid, enc, code, desc]


def _make_med(
    start: str,
    stop: str,
    pid: str,
    code: str = "860975",
    desc: str = "24 HR Metformin hydrochloride 500 MG Extended Release Oral Tablet",
    base: str = "10.0",
    cov: str = "5.0",
    disp: str = "1",
    total: str = "10.0",
    enc: str = "E1",
    payer: str = "PAY1",
) -> list[str]:
    return [start, stop, pid, payer, enc, code, desc, base, cov, disp, total, "44054006", "Diabetes"]


def _make_obs(
    dt: str,
    pid: str,
    code: str = "4548-4",
    desc: str = "Hemoglobin A1c/Hemoglobin.total in Blood",
    val: str = "6.1",
    units: str = "%",
    typ: str = "numeric",
    enc: str = "E1",
) -> list[str]:
    return [dt, pid, enc, code, desc, val, units, typ]


def _write_clean_dataset(data_dir: Path) -> None:
    data_dir.mkdir(parents=True, exist_ok=True)
    _write_csv(data_dir / "patients.csv", list(TABLE_SCHEMAS["patients"].required_columns), [_make_patient("P1")])
    _write_csv(data_dir / "conditions.csv", list(TABLE_SCHEMAS["conditions"].required_columns), [_make_cond("2020-01-01", "", "P1")])
    _write_csv(data_dir / "medications.csv", list(TABLE_SCHEMAS["medications"].required_columns), [_make_med("2020-02-01T10:00:00Z", "", "P1")])
    _write_csv(data_dir / "observations.csv", list(TABLE_SCHEMAS["observations"].required_columns), [_make_obs("2020-03-01T10:00:00Z", "P1")])


def test_missing_required_file_aborts(tmp_path: Path) -> None:
    data_dir = tmp_path / "data"
    out_dir = tmp_path / "out"
    _write_clean_dataset(data_dir)
    (data_dir / "observations.csv").unlink()

    with pytest.raises(IngestionError, match="MISSING_REQUIRED_FILE"):
        run_ingestion(data_dir=data_dir, output_dir=out_dir, reference_date=REF_DATE)
    assert not (out_dir / "private" / "staging.duckdb").exists()


def test_missing_required_column_aborts_and_preserves_previous_db(tmp_path: Path) -> None:
    data_dir = tmp_path / "data"
    out_dir = tmp_path / "out"
    _write_clean_dataset(data_dir)
    run_ingestion(data_dir=data_dir, output_dir=out_dir, reference_date=REF_DATE)
    db_path = out_dir / "private" / "staging.duckdb"
    assert db_path.exists()
    original_bytes = db_path.read_bytes()

    bad_dir = tmp_path / "bad"
    _write_clean_dataset(bad_dir)
    bad_cols = [c for c in TABLE_SCHEMAS["patients"].required_columns if c != "BIRTHDATE"]
    _write_csv(bad_dir / "patients.csv", bad_cols, [["P1"] * len(bad_cols)])

    with pytest.raises(IngestionError, match="SCHEMA_MISSING_COLUMNS"):
        run_ingestion(data_dir=bad_dir, output_dir=out_dir, reference_date=REF_DATE)
    assert db_path.read_bytes() == original_bytes


def test_extra_column_ignored_with_warning(tmp_path: Path) -> None:
    data_dir = tmp_path / "data"
    out_dir = tmp_path / "out"
    _write_clean_dataset(data_dir)
    p_cols = list(TABLE_SCHEMAS["patients"].required_columns) + ["UNEXPECTED_NOTE"]
    _write_csv(data_dir / "patients.csv", p_cols, [_make_patient("P1") + ["should_drop"]])

    summary = run_ingestion(data_dir=data_dir, output_dir=out_dir, reference_date=REF_DATE)
    assert summary.tables["patients"].extra_columns_ignored == ("UNEXPECTED_NOTE",)
    assert any("SCHEMA_EXTRA_COLUMNS" in w for w in summary.warnings)

    con = duckdb.connect(str(out_dir / "private" / "staging.duckdb"), read_only=True)
    cols = [r[0] for r in con.execute("DESCRIBE staged_patients").fetchall()]
    con.close()
    assert "UNEXPECTED_NOTE" not in cols


def test_validation_rules_and_literal_null_preserved(tmp_path: Path) -> None:
    data_dir = tmp_path / "data"
    out_dir = tmp_path / "out"
    data_dir.mkdir()

    patients_rows = [
        _make_patient("P1", birth="1980-05-10", death="2022-01-01"),  # valid
        _make_patient("P1", birth="1980-05-10", death="2022-01-01"),  # EXACT_DUPLICATE
        _make_patient("P1", birth="1985-01-01"),                      # DUPLICATE_PATIENT_ID
        _make_patient("", birth="1980-05-10"),                        # MISSING_PATIENT_ID
        _make_patient("P_BAD_DATE", birth="2021-02-30"),              # INVALID_DATE
        _make_patient("P_FUTURE", birth="2029-01-01"),                # FUTURE_DATE
        _make_patient("P_DEAD_EARLY", birth="1990-05-01", death="1989-01-01"),  # DEATH_BEFORE_BIRTH
        _make_patient("P_BAD_NUM", birth="1990-05-01", exp="-5.0"),   # INVALID_NUMERIC
        _make_patient("P_NAN", birth="1990-05-01", cov="NaN"),        # INVALID_NUMERIC
    ]
    _write_csv(data_dir / "patients.csv", list(TABLE_SCHEMAS["patients"].required_columns), patients_rows)

    cond_rows = [
        _make_cond("2020-01-01", "", "P1"),                           # valid
        _make_cond("2020-01-01", "", "P1"),                           # EXACT_DUPLICATE
        _make_cond("2020-01-01", "", ""),                             # MISSING_PATIENT_REF
        _make_cond("2020-01-01", "", "NO_SUCH_PATIENT"),              # UNKNOWN_PATIENT
        _make_cond("2021-02-30", "", "P1"),                           # INVALID_DATE
        _make_cond("2028-01-01", "", "P1"),                           # FUTURE_DATE
        _make_cond("2020-06-10", "2020-06-01", "P1"),                 # STOP_BEFORE_START
        _make_cond("1979-12-31", "", "P1"),                           # EVENT_BEFORE_BIRTHDATE
    ]
    _write_csv(data_dir / "conditions.csv", list(TABLE_SCHEMAS["conditions"].required_columns), cond_rows)

    med_rows = [
        _make_med("2020-02-01T10:00:00Z", "", "P1"),                                        # valid
        # Non-exact overlap (same patient/code/start/stop, different cost) -> MUST BE KEPT!
        _make_med("2020-02-01T10:00:00Z", "", "P1", base="12.5", total="12.5"),             # valid (kept!)
        # Post-death +1 day -> MUST BE RETAINED in Phase 3 (flagged in Phase 4)
        _make_med("2022-01-02T01:00:00Z", "", "P1"),                                        # valid (kept!)
        _make_med("2020-05-10T10:00:00Z", "2020-05-10T09:00:00Z", "P1"),                    # STOP_BEFORE_START (sub-day!)
        _make_med("2020-05-10T10:00:00Z", "2020-05-05T10:00:00Z", "P1"),                    # STOP_BEFORE_START
        _make_med("1979-01-01T10:00:00Z", "", "P1"),                                        # EVENT_BEFORE_BIRTHDATE
        _make_med("2020-02-01T10:00:00Z", "", "P1", disp="0"),                              # INVALID_NUMERIC
        _make_med("2020-02-01T10:00:00Z", "", "P1", disp="1.5"),                            # INVALID_NUMERIC
        _make_med("2020-02-01T10:00:00Z", "", "P1", total="-1"),                            # INVALID_NUMERIC
        _make_med("2020-02-01T10:00:00Z", "", "GHOST"),                                     # UNKNOWN_PATIENT
    ]
    _write_csv(data_dir / "medications.csv", list(TABLE_SCHEMAS["medications"].required_columns), med_rows)

    obs_rows = [
        _make_obs("2020-03-01T10:00:00Z", "P1"),                                             # valid
        _make_obs("2020-03-01T10:00:00Z", "P1"),                                             # EXACT_DUPLICATE
        _make_obs("2022-01-01T12:00:00Z", "P1", code="69453-9", desc="Cause of Death", val="Diabetes", units="null", typ="text"),  # literal 'null' preserved!
        _make_obs("2020-03-02T10:00:00Z", "P1", typ="boolean"),                              # INVALID_OBS_TYPE
        _make_obs("2020-03-02T10:00:00Z", "P1", val="", typ="numeric"),                      # MISSING_NUMERIC_VALUE
        _make_obs("2020-03-02T10:00:00Z", "P1", val="not_a_num", typ="numeric"),             # INVALID_NUMERIC_VALUE
        _make_obs("2020-03-02T10:00:00Z", "P1", val="Inf", typ="numeric"),                   # INVALID_NUMERIC_VALUE
        _make_obs("1980-05-09T23:59:59Z", "P1"),                                             # EVENT_BEFORE_BIRTHDATE
        _make_obs("2020-03-02T10:00:00Z", "NO_SUCH_PATIENT"),                                # UNKNOWN_PATIENT
    ]
    _write_csv(data_dir / "observations.csv", list(TABLE_SCHEMAS["observations"].required_columns), obs_rows)

    summary = run_ingestion(data_dir=data_dir, output_dir=out_dir, reference_date=REF_DATE)
    assert summary.all_tables_reconciled is True

    # Patients
    ps = summary.tables["patients"]
    assert ps.source_rows == 9 and ps.valid_rows == 1
    assert ps.rejection_counts_by_reason == {
        "DEATH_BEFORE_BIRTH": 1,
        "DUPLICATE_PATIENT_ID": 1,
        "EXACT_DUPLICATE": 1,
        "FUTURE_DATE": 1,
        "INVALID_DATE": 1,
        "INVALID_NUMERIC": 2,
        "MISSING_PATIENT_ID": 1,
    }

    # Conditions
    cs = summary.tables["conditions"]
    assert cs.source_rows == 8 and cs.valid_rows == 1
    assert cs.rejection_counts_by_reason == {
        "EVENT_BEFORE_BIRTHDATE": 1,
        "EXACT_DUPLICATE": 1,
        "FUTURE_DATE": 1,
        "INVALID_DATE": 1,
        "MISSING_PATIENT_REF": 1,
        "STOP_BEFORE_START": 1,
        "UNKNOWN_PATIENT": 1,
    }

    # Medications (non-exact overlap + post-death retained!)
    ms = summary.tables["medications"]
    assert ms.source_rows == 10 and ms.valid_rows == 3
    assert ms.rejection_counts_by_reason == {
        "EVENT_BEFORE_BIRTHDATE": 1,
        "INVALID_NUMERIC": 3,
        "STOP_BEFORE_START": 2,
        "UNKNOWN_PATIENT": 1,
    }

    # Observations
    os_ = summary.tables["observations"]
    assert os_.source_rows == 9 and os_.valid_rows == 2
    assert os_.rejection_counts_by_reason == {
        "EVENT_BEFORE_BIRTHDATE": 1,
        "EXACT_DUPLICATE": 1,
        "INVALID_NUMERIC_VALUE": 2,
        "INVALID_OBS_TYPE": 1,
        "MISSING_NUMERIC_VALUE": 1,
        "UNKNOWN_PATIENT": 1,
    }

    # Verify literal 'null' string was NOT silently turned into SQL NULL during ingestion
    con = duckdb.connect(str(out_dir / "private" / "staging.duckdb"), read_only=True)
    unit_val = con.execute("SELECT UNITS FROM staged_observations WHERE CODE = '69453-9'").fetchone()[0]
    audit_dump = json.dumps(con.execute("SELECT * FROM audit_rejected_rows").fetchall())
    con.close()
    assert unit_val == "null"

    # Verify NO raw patient identifiers / SSNs / names leaked into audit table or JSON summary
    summary_text = (out_dir / "reports" / "ingestion_summary.json").read_text(encoding="utf-8")
    for sensitive in ("000-00-0001", "D1234", "P1234", "NO_SUCH_PATIENT", "P_BAD_DATE", "123 St", "Test"):
        assert sensitive not in audit_dump
        assert sensitive not in summary_text


def test_malformed_csv_row_width_captured(tmp_path: Path) -> None:
    data_dir = tmp_path / "data"
    out_dir = tmp_path / "out"
    _write_clean_dataset(data_dir)
    # Append BOTH a too-short row AND a too-wide row (must NOT be silently truncated!)
    with (data_dir / "conditions.csv").open("a", encoding="utf-8", newline="") as f:
        f.write("2020-02-02,only_two_cols\n")
        f.write("2020-02-03,,P1,E2,44054006,Diabetes,EXTRA_COL\n")

    summary = run_ingestion(data_dir=data_dir, output_dir=out_dir, reference_date=REF_DATE)
    cs = summary.tables["conditions"]
    assert cs.source_rows == 3
    assert cs.valid_rows == 1
    assert cs.malformed_rows == 2
    assert cs.rejection_counts_by_reason.get("MALFORMED_ROW_WIDTH") == 2
    assert cs.reconciled is True


def test_legitimate_future_stop_date_allowed_while_future_start_rejected(tmp_path: Path) -> None:
    data_dir = tmp_path / "data"
    out_dir = tmp_path / "out"
    _write_clean_dataset(data_dir)
    _write_csv(
        data_dir / "medications.csv",
        list(TABLE_SCHEMAS["medications"].required_columns),
        [
            # Valid active prescription with future planned STOP date (e.g. 90-day supply)
            _make_med("2026-12-27T08:00:00Z", "2027-03-27T08:00:00Z", "P1"),
            # Invalid prescription starting in the future -> MUST be rejected
            _make_med("2027-01-10T08:00:00Z", "2027-02-10T08:00:00Z", "P1"),
        ],
    )
    _write_csv(
        data_dir / "conditions.csv",
        list(TABLE_SCHEMAS["conditions"].required_columns),
        [
            # Valid condition with projected future STOP date
            _make_cond("2026-12-01", "2027-06-01", "P1"),
            # Invalid condition starting in the future
            _make_cond("2027-02-01", "", "P1"),
        ],
    )

    summary = run_ingestion(data_dir=data_dir, output_dir=out_dir, reference_date=REF_DATE)
    assert summary.tables["medications"].valid_rows == 1
    assert summary.tables["medications"].rejection_counts_by_reason == {"FUTURE_DATE": 1}
    assert summary.tables["conditions"].valid_rows == 1
    assert summary.tables["conditions"].rejection_counts_by_reason == {"FUTURE_DATE": 1}


def test_reproducibility_across_repeated_runs(tmp_path: Path) -> None:
    data_dir = tmp_path / "data"
    out1 = tmp_path / "out1"
    out2 = tmp_path / "out2"
    _write_clean_dataset(data_dir)

    s1 = run_ingestion(data_dir=data_dir, output_dir=out1, reference_date=REF_DATE)
    s2 = run_ingestion(data_dir=data_dir, output_dir=out2, reference_date=REF_DATE)
    assert s1.total_source_rows == s2.total_source_rows
    assert s1.total_valid_rows == s2.total_valid_rows
    assert s1.total_rejected_rows == s2.total_rejected_rows
    assert s1.total_deduplicated_rows == s2.total_deduplicated_rows
    for name in s1.tables:
        assert s1.tables[name].rejection_counts_by_reason == s2.tables[name].rejection_counts_by_reason
