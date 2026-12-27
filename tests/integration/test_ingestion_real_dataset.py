"""Integration tests for Phase 3 ingestion on the full dataset/ folder."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import duckdb
import pytest

from src.config import DEFAULT_DATA_DIR
from src.ingestion.loader import run_ingestion


@pytest.mark.skipif(not DEFAULT_DATA_DIR.exists(), reason="Original dataset/ folder not present")
def test_full_dataset_ingestion_reconciles_and_matches_baseline(tmp_path: Path) -> None:
    summary = run_ingestion(
        data_dir=DEFAULT_DATA_DIR,
        output_dir=tmp_path,
        reference_date=date(2026, 12, 27),
    )

    assert summary.all_tables_reconciled is True
    assert summary.warnings == []

    # Exact Phase 1 structural source counts
    assert summary.tables["patients"].source_rows == 3539
    assert summary.tables["conditions"].source_rows == 35874
    assert summary.tables["medications"].source_rows == 371210
    assert summary.tables["observations"].source_rows == 1480409

    # Expected baseline exclusions
    assert summary.tables["patients"].valid_rows == 3539
    assert summary.tables["patients"].rejected_rows == 0
    assert summary.tables["patients"].deduplicated_rows == 0

    assert summary.tables["conditions"].valid_rows == 35874
    assert summary.tables["conditions"].rejected_rows == 0
    assert summary.tables["conditions"].deduplicated_rows == 0

    assert summary.tables["medications"].rejection_counts_by_reason == {"STOP_BEFORE_START": 70}
    assert summary.tables["medications"].valid_rows == 371210 - 70

    assert summary.tables["observations"].rejection_counts_by_reason == {"EXACT_DUPLICATE": 1249}
    assert summary.tables["observations"].valid_rows == 1480409 - 1249

    # Verify zero orphan foreign keys in staged DuckDB and literal 'null' retained for Phase 4
    con = duckdb.connect(str(tmp_path / "private" / "staging.duckdb"), read_only=True)
    for child in ("staged_conditions", "staged_medications", "staged_observations"):
        orphans = con.execute(
            f"""
            SELECT count(*) FROM {child} c
            LEFT JOIN staged_patients p ON trim(c."PATIENT") = trim(p."Id")
            WHERE p."Id" IS NULL
            """
        ).fetchone()[0]
        assert orphans == 0, f"Orphan FK found in {child}"

    null_units = con.execute(
        "SELECT count(*) FROM staged_observations WHERE UNITS = 'null'"
    ).fetchone()[0]
    assert null_units == 1539
    con.close()
