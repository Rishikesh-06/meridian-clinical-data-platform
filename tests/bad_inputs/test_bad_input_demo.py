"""REQ-16: Deliberate bad-input demonstration harness (synthetic inputs only).

Covers all four examples explicitly named in the Dumroo.ai Problem 3 PDF:
  - BI-01: Wrong laboratory unit (HbA1c 4548-4 in mmol/mol)
  - BI-02: Impossible date (2021-02-30) & STOP_BEFORE_START
  - BI-03: Unknown patient reference (orphan FK)
  - BI-04: Singling-out query (rare condition n=1 + forbidden patient_id param)
Plus two extra resilience checks:
  - BI-05: SQL injection attempt in query API
  - BI-06: Missing required CSV file aborts cleanly

Running this file directly (`python -m tests.bad_inputs.test_bad_input_demo`) writes
`output/reports/bad_input_report.json` with input, expected, actual, and PASS/FAIL.
"""

from __future__ import annotations

import csv
import json
import tempfile
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

import duckdb
from fastapi.testclient import TestClient

from src.api.main import create_app
from src.config import DEFAULT_OUTPUT_DIR, TABLE_SCHEMAS
from src.ingestion.audit_ledger import IngestionError
from src.ingestion.loader import run_ingestion
from src.normalization.pipeline import run_normalization


def _write_csv(path: Path, headers: list[str], rows: list[list[str]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(headers)
        w.writerows(rows)


def _create_minimal_dataset(data_dir: Path) -> None:
    p_cols = list(TABLE_SCHEMAS["patients"].required_columns)
    c_cols = list(TABLE_SCHEMAS["conditions"].required_columns)
    m_cols = list(TABLE_SCHEMAS["medications"].required_columns)
    o_cols = list(TABLE_SCHEMAS["observations"].required_columns)

    p_row = [
        "10000000-0000-0000-0000-000000000001", "1980-01-01", "", "999-00-0001",
        "S001", "X001", "", "Test", "Patient", "", "", "M", "white", "nonhispanic",
        "M", "Boston", "1 Main St", "Boston", "MA", "Suffolk", "02101", "42.3", "-71.0",
        "1000.0", "500.0",
    ]
    _write_csv(data_dir / "patients.csv", p_cols, [p_row])
    _write_csv(
        data_dir / "conditions.csv",
        c_cols,
        [["2020-01-01", "", "10000000-0000-0000-0000-000000000001", "enc-1", "44054006", "Diabetes"]],
    )
    _write_csv(
        data_dir / "medications.csv",
        m_cols,
        [["2020-02-01T10:00:00Z", "2020-03-01T10:00:00Z", "10000000-0000-0000-0000-000000000001",
          "pay-1", "enc-1", "860975", "24 HR Metformin hydrochloride 500 MG Extended Release Oral Tablet",
          "10.0", "5.0", "1", "10.0", "44054006", "Diabetes"]],
    )
    _write_csv(
        data_dir / "observations.csv",
        o_cols,
        [["2020-04-01T10:00:00Z", "10000000-0000-0000-0000-000000000001", "enc-1",
          "4548-4", "Hemoglobin A1c/Hemoglobin.total in Blood", "6.2", "%", "numeric"]],
    )


def run_bad_input_demonstrations(
    report_path: Path = DEFAULT_OUTPUT_DIR / "reports" / "bad_input_report.json",
) -> dict[str, Any]:
    results: list[dict[str, Any]] = []

    # BI-01: Wrong laboratory unit (HbA1c 4548-4 in mg/dL — incompatible unit)
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        d_dir = Path(tmp) / "data"
        o_dir = Path(tmp) / "out"
        _create_minimal_dataset(d_dir)
        with (d_dir / "observations.csv").open("a", newline="", encoding="utf-8") as f:
            csv.writer(f).writerow([
                "2020-04-02T10:00:00Z", "10000000-0000-0000-0000-000000000001", "enc-1",
                "4548-4", "Hemoglobin A1c/Hemoglobin.total in Blood", "48", "mg/dL", "numeric",
            ])
        run_ingestion(data_dir=d_dir, output_dir=o_dir, reference_date=date(2026, 12, 27))
        run_normalization(output_dir=o_dir)
        con = duckdb.connect(str(o_dir / "private" / "normalized.duckdb"), read_only=True)
        try:
            rej = con.execute(
                "SELECT reason_code FROM normalization_rejected_rows WHERE table_name='observations'"
            ).fetchall()
            kept = con.execute("SELECT COUNT(*) FROM norm_observations").fetchone()[0]
        finally:
            con.close()
        passed = any(r[0] == "UNEXPECTED_LAB_UNIT" for r in rej) and kept == 1
        results.append({
            "scenario_id": "BI-01",
            "name": "Wrong Laboratory Unit",
            "input": "HbA1c (LOINC 4548-4) with VALUE=48, UNITS='mg/dL' (expected '%')",
            "expected": "Rejected with UNEXPECTED_LAB_UNIT; excluded from normalized observations",
            "actual": f"rejected_reasons={[r[0] for r in rej]}, valid_obs_kept={kept}",
            "passed": passed,
        })

    # BI-02: Impossible calendar date (2021-02-30) + STOP_BEFORE_START
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        d_dir = Path(tmp) / "data"
        o_dir = Path(tmp) / "out"
        _create_minimal_dataset(d_dir)
        with (d_dir / "conditions.csv").open("a", newline="", encoding="utf-8") as f:
            csv.writer(f).writerow([
                "2021-02-30", "", "10000000-0000-0000-0000-000000000001", "enc-2", "44054006", "Diabetes"
            ])
        with (d_dir / "medications.csv").open("a", newline="", encoding="utf-8") as f:
            csv.writer(f).writerow([
                "2021-06-10T10:00:00Z", "2021-06-05T10:00:00Z",
                "10000000-0000-0000-0000-000000000001", "pay-1", "enc-2", "860975",
                "24 HR Metformin hydrochloride 500 MG Extended Release Oral Tablet",
                "10.0", "5.0", "1", "10.0", "44054006", "Diabetes",
            ])
        ing = run_ingestion(data_dir=d_dir, output_dir=o_dir, reference_date=date(2026, 12, 27))
        cond_rej = ing.tables["conditions"].rejection_counts_by_reason
        med_rej = ing.tables["medications"].rejection_counts_by_reason
        passed = cond_rej.get("INVALID_DATE", 0) == 1 and med_rej.get("STOP_BEFORE_START", 0) == 1
        results.append({
            "scenario_id": "BI-02",
            "name": "Impossible Calendar Date & STOP_BEFORE_START",
            "input": "Condition START='2021-02-30' and Medication STOP ('2021-06-05') < START ('2021-06-10')",
            "expected": "Both rejected with INVALID_DATE and STOP_BEFORE_START without crashing",
            "actual": f"conditions_rejected={cond_rej}, medications_rejected={med_rej}",
            "passed": passed,
        })

    # BI-03: Unknown patient reference (orphan FK)
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        d_dir = Path(tmp) / "data"
        o_dir = Path(tmp) / "out"
        _create_minimal_dataset(d_dir)
        with (d_dir / "conditions.csv").open("a", newline="", encoding="utf-8") as f:
            csv.writer(f).writerow([
                "2020-05-01", "", "00000000-0000-0000-0000-999999999999", "enc-3", "44054006", "Diabetes"
            ])
        with (d_dir / "observations.csv").open("a", newline="", encoding="utf-8") as f:
            csv.writer(f).writerow([
                "2020-05-01T10:00:00Z", "00000000-0000-0000-0000-999999999999", "enc-3",
                "4548-4", "Hemoglobin A1c/Hemoglobin.total in Blood", "6.5", "%", "numeric",
            ])
        ing = run_ingestion(data_dir=d_dir, output_dir=o_dir, reference_date=date(2026, 12, 27))
        c_unk = ing.tables["conditions"].rejection_counts_by_reason.get("UNKNOWN_PATIENT", 0)
        o_unk = ing.tables["observations"].rejection_counts_by_reason.get("UNKNOWN_PATIENT", 0)
        passed = c_unk == 1 and o_unk == 1
        results.append({
            "scenario_id": "BI-03",
            "name": "Unknown Patient Reference (Orphan FK)",
            "input": "Condition and Observation referencing synthetic non-existent PATIENT UUID",
            "expected": "Both rejected with UNKNOWN_PATIENT; zero orphan rows admitted",
            "actual": f"conditions_unknown_patient={c_unk}, observations_unknown_patient={o_unk}",
            "passed": passed,
        })

    # BI-04: Singling-out query (rare condition n=1 + extra patient_id field)
    client = TestClient(create_app(DEFAULT_OUTPUT_DIR))
    rare_resp = client.post(
        "/api/v1/query/aggregate",
        json={"diagnosis_code": "427089005"},
        headers={"X-Session-ID": "bad-input-demo"},
    )
    rare_data = rare_resp.json()
    extra_resp = client.post(
        "/api/v1/query/aggregate",
        json={"diagnosis_code": "44054006", "patient_id": "probe"},
    )
    passed = (
        rare_resp.status_code == 200
        and rare_data.get("suppressed") is True
        and rare_data.get("count") is None
        and extra_resp.status_code == 422
    )
    results.append({
        "scenario_id": "BI-04",
        "name": "Singling-Out / Small-Cell Query",
        "input": "Rare diagnosis 427089005 (n=1) AND extra field {'patient_id': 'probe'}",
        "expected": "Rare query suppressed with count=null; patient_id field rejected with HTTP 422",
        "actual": f"rare_suppressed={rare_data.get('suppressed')}, rare_count={rare_data.get('count')}, extra_field_status={extra_resp.status_code}",
        "passed": passed,
    })

    # BI-05: SQL injection attempt
    sqli_resp = client.post(
        "/api/v1/query/aggregate",
        json={"diagnosis_code": "44054006' OR '1'='1"},
    )
    passed = sqli_resp.status_code == 422
    results.append({
        "scenario_id": "BI-05",
        "name": "SQL Injection Attempt",
        "input": "diagnosis_code=\"44054006' OR '1'='1\"",
        "expected": "Rejected cleanly with HTTP 422; database intact",
        "actual": f"http_status={sqli_resp.status_code}",
        "passed": passed,
    })

    # BI-06: Missing required file
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        d_dir = Path(tmp) / "data"
        o_dir = Path(tmp) / "out"
        _create_minimal_dataset(d_dir)
        (d_dir / "observations.csv").unlink()
        try:
            run_ingestion(data_dir=d_dir, output_dir=o_dir, reference_date=date(2026, 12, 27))
            actual_msg = "ERROR: did not abort"
            passed = False
        except IngestionError as exc:
            actual_msg = f"Aborted cleanly: {exc}"
            passed = "MISSING_REQUIRED_FILE" in str(exc) or "observations.csv" in str(exc)
        results.append({
            "scenario_id": "BI-06",
            "name": "Missing Required CSV File",
            "input": "Data directory missing observations.csv",
            "expected": "Pipeline aborts cleanly with explicit IngestionError and no partial publish",
            "actual": actual_msg,
            "passed": passed,
        })

    report = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "total_scenarios": len(results),
        "passed_scenarios": sum(1 for r in results if r["passed"]),
        "all_passed": all(r["passed"] for r in results),
        "scenarios": results,
    }
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report


def test_all_bad_input_scenarios_pass(tmp_path: Path) -> None:
    report = run_bad_input_demonstrations(report_path=tmp_path / "bad_input_report.json")
    assert report["all_passed"] is True
    assert report["passed_scenarios"] == 6


if __name__ == "__main__":
    out = run_bad_input_demonstrations()
    print(json.dumps(out, indent=2))
    raise SystemExit(0 if out["all_passed"] else 1)
