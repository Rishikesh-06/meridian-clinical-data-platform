"""Integration tests for Phase 4 normalization on the full baseline dataset."""

from __future__ import annotations

import json
from pathlib import Path

import duckdb
import pytest

from src.config import DEFAULT_OUTPUT_DIR
from src.normalization.pipeline import run_normalization


@pytest.mark.skipif(
    not (DEFAULT_OUTPUT_DIR / "private" / "staging.duckdb").exists(),
    reason="staging.duckdb not yet created by Phase 3",
)
def test_full_dataset_normalization_quality_and_privacy(tmp_path: Path) -> None:
    # Copy-free read of staging.duckdb? Pipeline opens staging READ_ONLY; run directly on DEFAULT_OUTPUT_DIR
    summary = run_normalization(output_dir=DEFAULT_OUTPUT_DIR)
    assert summary.tables_reconciled is True

    report_path = Path(summary.report_path)
    report_text = report_path.read_text(encoding="utf-8")
    report = json.loads(report_text)

    # Reconciliation & row counts
    assert report["table_counts"]["patients"]["normalized_output_rows"] == 3539
    assert report["table_counts"]["conditions"]["normalized_output_rows"] == 35874
    assert report["table_counts"]["medications"]["normalized_output_rows"] == 371140
    assert report["table_counts"]["observations"]["normalized_output_rows"] == 1479160
    assert report["table_counts"]["observations"]["normalization_rejected_rows"] == 0

    # Drug normalization sanity
    dn = report["drug_normalization"]
    assert dn["distinct_raw_descriptions"] == 164
    assert dn["distinct_canonical_descriptions"] == 161
    assert dn["metformin_generic_names_matched"] == ["metformin"]
    assert dn["metformin_rows_matched"] == 28065

    # Unit normalization & anomalies
    us = report["laboratory_normalization"]["unit_status_counts"]
    assert us["MISSING_SENTINEL_NULL"] == 1539
    assert us["SYNONYM_MAPPED"] == 14670  # 30 [iU]/L + 14,640 mL/min
    assert us["FLAGGED_SUSPECTED_MISLABEL"] == 12773  # Globulin 10834-0 g/L preserved untouched!
    assert us.get("CONVERTED_IFCC_TO_NGSP", 0) == 0

    # HbA1c baseline
    hba1c = report["laboratory_normalization"]["hba1c_4548_4"]
    assert hba1c["total_rows"] == 31233  # 31,234 raw - 1 exact dup
    assert hba1c["canonical_percent_rows"] == 31233
    assert hba1c["rows_equal_5_7"] == 168

    # Post-death flags retained (Decision 3)
    # Note: 1 post-death duplicate was already deduplicated in Phase 3 (2,081 -> 2,080)
    # and all 53 remaining non-expected post-death observations occur exactly +1 day after DEATHDATE.
    pd_flags = report["data_quality_flags_by_table"]
    assert pd_flags["medications"]["POST_DEATH_TIMEZONE_BOUNDARY"] == 141
    assert pd_flags["observations"]["POST_DEATH_EXPECTED"] == 2027  # 1,502 CoD + 525 DALY/QALY/QOLS
    assert pd_flags["observations"]["POST_DEATH_TIMEZONE_BOUNDARY"] == 53
    assert pd_flags["observations"].get("POST_DEATH_CLINICAL", 0) == 0

    # Non-exact medication overlaps preserved (Decision 5)
    assert report["duplicates_summary"]["preserved_non_exact_medication_key_overlaps"] == 93

    # Check normalized DB directly: zero empty generic names, Globulin values unscaled
    con = duckdb.connect(summary.normalized_db_path, read_only=True)
    empty_gen = con.execute(
        "SELECT count(*) FROM norm_medications WHERE trim(generic_name) = ''"
    ).fetchone()[0]
    assert empty_gen == 0
    glob_med = con.execute(
        "SELECT round(median(value_numeric), 2) FROM norm_observations WHERE code = '10834-0' AND unit_normalized = 'g/L'"
    ).fetchone()[0]
    assert glob_med == 2.7  # NOT scaled to 27.0 or 0.27!

    # Zero raw UUIDs/SSNs inside data_quality_report.json
    sample_id = con.execute("SELECT patient_raw_id FROM norm_patients LIMIT 1").fetchone()[0]
    sample_ssn = con.execute('SELECT "SSN" FROM norm_patients LIMIT 1').fetchone()[0]
    con.close()
    assert sample_id not in report_text
    assert sample_ssn not in report_text
