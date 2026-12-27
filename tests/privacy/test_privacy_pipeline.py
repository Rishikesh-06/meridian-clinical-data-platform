"""Integration & privacy tests verifying Phase 5 outputs on the real dataset."""

from __future__ import annotations

import json
from pathlib import Path

import duckdb

from src.config import DEFAULT_OUTPUT_DIR, EXCLUDED_RESEARCH_MED_COST_COLUMNS, FORBIDDEN_RESEARCH_PATIENT_COLUMNS

RESEARCH_DB = DEFAULT_OUTPUT_DIR / "research" / "clinical_research.duckdb"
AUDIT_DB = DEFAULT_OUTPUT_DIR / "private" / "private_audit.duckdb"
PRIVACY_REPORT = DEFAULT_OUTPUT_DIR / "reports" / "privacy_report.json"


def test_research_db_and_report_exist() -> None:
    assert RESEARCH_DB.exists(), "Run 'python -m src.cli deidentify' first."
    assert AUDIT_DB.exists()
    assert PRIVACY_REPORT.exists()


def test_privacy_report_leak_scan_passed_zero_hits() -> None:
    report = json.loads(PRIVACY_REPORT.read_text(encoding="utf-8"))
    assert report["leak_scan"]["passed"] is True
    assert report["leak_scan"]["failed_checks"] == 0
    assert report["leak_scan"]["total_hits"] == 0
    assert report["pseudonymization"]["collisions_detected"] == 0
    assert report["pseudonymization"]["key_persisted_in_outputs"] is False
    assert report["pseudonymization"]["digest_hex_length"] == 64


def test_research_db_has_no_forbidden_columns_or_costs() -> None:
    forbidden_lower = {
        *(c.lower() for c in FORBIDDEN_RESEARCH_PATIENT_COLUMNS),
        *(c.lower() for c in EXCLUDED_RESEARCH_MED_COST_COLUMNS),
        "base_cost",
        "payer_coverage",
        "total_cost",
        "birth_date",
        "death_date",
        "patient_raw_id",
    }
    con = duckdb.connect(str(RESEARCH_DB), read_only=True)
    try:
        cols = con.execute(
            """
            SELECT table_name, column_name
            FROM information_schema.columns
            WHERE table_schema = 'main'
            """
        ).fetchall()
        bad = [f"{t}.{c}" for t, c in cols if c.lower() in forbidden_lower]
        assert bad == [], f"Forbidden columns present in research DB: {bad}"
    finally:
        con.close()


def test_research_db_row_counts_fk_and_token_format() -> None:
    con = duckdb.connect(str(RESEARCH_DB), read_only=True)
    try:
        assert con.execute("SELECT count(*) FROM patients").fetchone()[0] == 3539
        assert con.execute("SELECT count(*) FROM conditions").fetchone()[0] == 35874
        assert con.execute("SELECT count(*) FROM medications").fetchone()[0] == 371140
        assert con.execute("SELECT count(*) FROM observations").fetchone()[0] == 1479160

        for tbl in ("conditions", "medications", "observations"):
            orphans = con.execute(
                f"SELECT count(*) FROM {tbl} c LEFT JOIN patients p ON c.patient_id = p.patient_id WHERE p.patient_id IS NULL"
            ).fetchone()[0]
            assert orphans == 0

        # Race grouping merged native + other -> other_or_native (no cell < 10)
        race_map = dict(
            con.execute("SELECT race_group, count(*) FROM patients GROUP BY 1").fetchall()
        )
        assert "native" not in race_map
        assert "other" not in race_map
        assert race_map.get("other_or_native", 0) == 12
    finally:
        con.close()


def test_private_audit_db_contains_rejected_rows_with_hmac() -> None:
    con = duckdb.connect(str(AUDIT_DB), read_only=True)
    try:
        total_rej = con.execute("SELECT count(*) FROM rejected_rows").fetchone()[0]
        assert total_rej == 1319  # 70 STOP_BEFORE_START + 1249 EXACT_DUPLICATE
        bad_hmac = con.execute(
            "SELECT count(*) FROM rejected_rows WHERE NOT regexp_matches(row_hmac, '^ROW_[0-9A-F]{64}$')"
        ).fetchone()[0]
        assert bad_hmac == 0
    finally:
        con.close()
