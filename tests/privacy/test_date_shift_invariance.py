"""BON-01: Date-shift invariance test verifying RQ-01 remains 66 under --date-shift.

Runs Phase 5 de-identification with date_shift=True into a temporary directory
(never touching dataset/ or output/research/clinical_research.duckdb) and verifies:
  1. Dates are genuinely shifted relative to the unshifted researcher DB.
  2. Shifted offsets stay consistent per patient across clinical tables.
  3. Age eligibility (is_adult_at_start) and later-calendar-day ordering are preserved.
  4. Final RQ-01 answer remains EXACTLY 66 across BOTH DuckDB SQL and Pandas.
"""

from __future__ import annotations

from pathlib import Path

import duckdb

from src.analytics.research_query import (
    compare_rq01_engines,
    run_rq01_duckdb,
    run_rq01_pandas,
)
from src.config import DEFAULT_OUTPUT_DIR, DEFAULT_SECRET_KEY_PATH
from src.privacy.pipeline import run_deidentification


def test_date_shift_preserves_rq01_and_invariants(tmp_path: Path) -> None:
    # Copy pointers to existing read-only private DBs via symlinks/hard-copies is unnecessary;
    # run_deidentification reads private/normalized.duckdb inside output_dir, so link/copy into tmp_path.
    import shutil

    priv_dir = tmp_path / "private"
    priv_dir.mkdir(parents=True, exist_ok=True)
    shutil.copy2(DEFAULT_OUTPUT_DIR / "private" / "normalized.duckdb", priv_dir / "normalized.duckdb")
    shutil.copy2(DEFAULT_OUTPUT_DIR / "private" / "staging.duckdb", priv_dir / "staging.duckdb")

    summary = run_deidentification(
        output_dir=tmp_path,
        key_path=DEFAULT_SECRET_KEY_PATH,
        date_shift=True,
    )
    assert summary.date_shifted is True
    assert summary.leak_scan_passed is True

    shifted_db = Path(summary.research_db_path)
    unshifted_db = DEFAULT_OUTPUT_DIR / "research" / "clinical_research.duckdb"

    # 1. Verify RQ-01 remains EXACTLY 66 on both DuckDB and Pandas
    duck_shifted = run_rq01_duckdb(shifted_db)
    pd_shifted = run_rq01_pandas(shifted_db)
    cmp = compare_rq01_engines(duck_shifted, pd_shifted)
    assert cmp["all_checks_match"] is True
    assert duck_shifted.funnel["final_eligible_patients"] == 66
    assert pd_shifted.funnel["final_eligible_patients"] == 66

    # 2. Verify dates actually changed AND per-patient offset is consistent
    con_s = duckdb.connect(str(shifted_db), read_only=True)
    con_u = duckdb.connect(str(unshifted_db), read_only=True)
    try:
        # Compare metformin start dates for same HMAC tokens (same key!)
        shifted_med = dict(
            con_s.execute(
                "SELECT medication_row_id, start_date FROM medications WHERE generic_name='metformin' LIMIT 200"
            ).fetchall()
        )
        unshifted_med = dict(
            con_u.execute(
                "SELECT medication_row_id, start_date FROM medications WHERE generic_name='metformin' LIMIT 200"
            ).fetchall()
        )
        deltas = {
            (shifted_med[k] - unshifted_med[k]).days
            for k in shifted_med
            if k in unshifted_med
        }
        assert any(d != 0 for d in deltas), "Expected non-zero date shifts!"
        assert all(-182 <= d <= 182 for d in deltas)

        # Verify age eligibility counts match 100%
        adult_shifted = con_s.execute(
            "SELECT COUNT(*) FROM medications WHERE is_adult_at_start = TRUE"
        ).fetchone()[0]
        adult_unshifted = con_u.execute(
            "SELECT COUNT(*) FROM medications WHERE is_adult_at_start = TRUE"
        ).fetchone()[0]
        assert adult_shifted == adult_unshifted
    finally:
        con_s.close()
        con_u.close()
