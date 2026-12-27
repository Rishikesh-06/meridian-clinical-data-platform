"""Synthetic edge-case tests for RQ-01 across BOTH DuckDB SQL and Pandas.

Explicitly tests all 14 required edge cases with zero real patient data.
"""

from __future__ import annotations

from datetime import date
from pathlib import Path

import duckdb
import pandas as pd

from src.analytics.research_query import (
    compare_rq01_engines,
    run_rq01_duckdb,
    run_rq01_pandas,
)
from src.privacy.deidentify import exact_age_years


def _build_synthetic_research_db(tmp_path: Path) -> Path:
    """Create a tiny synthetic researcher DB covering all 14 RQ-01 edge cases.

    Case-by-case expected eligibility:
      P01 — Exactly 18 on first metformin date, T2D, HbA1c 5.8 day+1     -> INCLUDED
      P02 — 17 yrs 364 days (1 day younger than 18), T2D, HbA1c 6.2 day+1 -> EXCLUDED
      P03 — T2D, NO metformin, HbA1c 7.0                                  -> EXCLUDED
      P04 — Metformin (adult), NO T2D, HbA1c 7.0                          -> EXCLUDED
      P05 — Adult T2D + metformin, HbA1c EXACTLY 5.7 day+10               -> EXCLUDED
      P06 — Adult T2D + metformin, HbA1c 5.71 day+10                      -> INCLUDED
      P07 — Adult T2D + metformin, HbA1c 6.5 on SAME calendar day         -> EXCLUDED
      P08 — Adult T2D + metformin, HbA1c 6.5 ONE calendar day later       -> INCLUDED
      P09 — Multiple metformin STARTs (2019-01-01 & 2020-01-01), HbA1c
            6.1 on 2019-06-01 (between them) -> uses earliest 2019-01-01  -> INCLUDED
      P10 — Combination medication 'sitagliptin / metformin' + T2D + 6.0  -> INCLUDED
      P11 — Multiple qualifying HbA1c obs (6.0, 6.5, 7.2) -> counted ONCE -> INCLUDED
      P12 — Duplicate clinical records (2 identical T2D, 2 identical met,
            2 identical HbA1c 6.3) -> counted ONCE                        -> INCLUDED
      P13 — Missing/NULL clinical dates (NULL start_date / NULL obs_date) -> EXCLUDED
      P14 — Leap-year birthday 2000-02-29:
            - P14a starts metformin 2018-02-28 (age 17 -> EXCLUDED)
            - P14b starts metformin 2018-03-01 (age 18 -> INCLUDED)
    Expected final distinct eligible patients: 7
      {P01, P06, P08, P09, P10, P11, P12, P14b} -> actually 8!
    """
    db_path = tmp_path / "synthetic_research.duckdb"
    con = duckdb.connect(str(db_path))
    try:
        patient_ids = [
            "P01", "P02", "P03", "P04", "P05", "P06", "P07", "P08",
            "P09", "P10", "P11", "P12", "P13", "P14a", "P14b",
        ]
        con.execute("CREATE TABLE patients (patient_id VARCHAR PRIMARY KEY, age_band_at_cutoff VARCHAR, is_deceased BOOLEAN)")
        con.executemany("INSERT INTO patients VALUES (?, '30-39', FALSE)", [(p,) for p in patient_ids])

        # Conditions (44054006 = T2D)
        conditions = [
            ("P01", "44054006", "Diabetes", date(2020, 1, 1)),
            ("P02", "44054006", "Diabetes", date(2020, 1, 1)),
            ("P03", "44054006", "Diabetes", date(2020, 1, 1)),
            # P04 has Prediabetes only (no 44054006)
            ("P04", "15777000", "Prediabetes", date(2020, 1, 1)),
            ("P05", "44054006", "Diabetes", date(2020, 1, 1)),
            ("P06", "44054006", "Diabetes", date(2020, 1, 1)),
            ("P07", "44054006", "Diabetes", date(2020, 1, 1)),
            ("P08", "44054006", "Diabetes", date(2020, 1, 1)),
            ("P09", "44054006", "Diabetes", date(2019, 1, 1)),
            ("P10", "44054006", "Diabetes", date(2020, 1, 1)),
            ("P11", "44054006", "Diabetes", date(2020, 1, 1)),
            # P12 duplicate condition rows
            ("P12", "44054006", "Diabetes", date(2020, 1, 1)),
            ("P12", "44054006", "Diabetes", date(2020, 1, 1)),
            # P13 missing start_date
            ("P13", "44054006", "Diabetes", None),
            ("P14a", "44054006", "Diabetes", date(2018, 1, 1)),
            ("P14b", "44054006", "Diabetes", date(2018, 1, 1)),
        ]
        con.execute("CREATE TABLE conditions (patient_id VARCHAR, code VARCHAR, description VARCHAR, start_date DATE)")
        con.executemany("INSERT INTO conditions VALUES (?, ?, ?, ?)", conditions)

        # Verify leap-day & 18th-birthday booleans with exact_age_years helper
        assert exact_age_years(date(2002, 5, 10), date(2020, 5, 10)) == 18  # P01
        assert exact_age_years(date(2002, 5, 10), date(2020, 5, 9)) == 17   # P02
        assert exact_age_years(date(2000, 2, 29), date(2018, 2, 28)) == 17  # P14a
        assert exact_age_years(date(2000, 2, 29), date(2018, 3, 1)) == 18   # P14b

        medications = [
            ("P01", "860975", "metformin", date(2020, 5, 10), True, "NONE"),
            ("P02", "860975", "metformin", date(2020, 5, 9), False, "NONE"),
            # P03 has no metformin
            ("P04", "860975", "metformin", date(2020, 5, 10), True, "NONE"),
            ("P05", "860975", "metformin", date(2020, 5, 10), True, "NONE"),
            ("P06", "860975", "metformin", date(2020, 5, 10), True, "NONE"),
            ("P07", "860975", "metformin", date(2020, 5, 10), True, "NONE"),
            ("P08", "860975", "metformin", date(2020, 5, 10), True, "NONE"),
            # P09 multiple metformin start dates (HbA1c falls between them!)
            ("P09", "860975", "metformin", date(2019, 1, 1), True, "NONE"),
            ("P09", "860975", "metformin", date(2020, 1, 1), True, "NONE"),
            # P10 combination medication containing metformin
            ("P10", "999999", "sitagliptin / metformin", date(2020, 5, 10), True, "NONE"),
            ("P11", "860975", "metformin", date(2020, 5, 10), True, "NONE"),
            # P12 duplicate medication rows
            ("P12", "860975", "metformin", date(2020, 5, 10), True, "NONE"),
            ("P12", "860975", "metformin", date(2020, 5, 10), True, "NONE"),
            # P13 missing start_date
            ("P13", "860975", "metformin", None, True, "NONE"),
            # P14a/P14b leap-year age boundary
            ("P14a", "860975", "metformin", date(2018, 2, 28), False, "NONE"),
            ("P14b", "860975", "metformin", date(2018, 3, 1), True, "NONE"),
        ]
        con.execute(
            "CREATE TABLE medications (patient_id VARCHAR, code VARCHAR, generic_name VARCHAR, start_date DATE, is_adult_at_start BOOLEAN, data_quality_flag VARCHAR)"
        )
        con.executemany("INSERT INTO medications VALUES (?, ?, ?, ?, ?, ?)", medications)

        observations = [
            ("P01", "4548-4", date(2020, 5, 11), "numeric", 5.8, "%", "NONE"),
            ("P02", "4548-4", date(2020, 5, 10), "numeric", 6.2, "%", "NONE"),
            ("P03", "4548-4", date(2020, 5, 15), "numeric", 7.0, "%", "NONE"),
            ("P04", "4548-4", date(2020, 5, 15), "numeric", 7.0, "%", "NONE"),
            # P05: exactly 5.7 -> EXCLUDED
            ("P05", "4548-4", date(2020, 5, 20), "numeric", 5.7, "%", "NONE"),
            # P06: 5.71 -> INCLUDED
            ("P06", "4548-4", date(2020, 5, 20), "numeric", 5.71, "%", "NONE"),
            # P07: same calendar day -> EXCLUDED
            ("P07", "4548-4", date(2020, 5, 10), "numeric", 6.5, "%", "NONE"),
            # P08: one calendar day later -> INCLUDED
            ("P08", "4548-4", date(2020, 5, 11), "numeric", 6.5, "%", "NONE"),
            # P09: between first (2019-01-01) and second (2020-01-01) metformin -> INCLUDED
            ("P09", "4548-4", date(2019, 6, 1), "numeric", 6.1, "%", "NONE"),
            # P10: combo metformin -> INCLUDED
            ("P10", "4548-4", date(2020, 6, 1), "numeric", 6.0, "%", "NONE"),
            # P11: multiple qualifying HbA1c observations -> counted ONCE
            ("P11", "4548-4", date(2020, 5, 12), "numeric", 6.0, "%", "NONE"),
            ("P11", "4548-4", date(2020, 6, 12), "numeric", 6.5, "%", "NONE"),
            ("P11", "4548-4", date(2020, 7, 12), "numeric", 7.2, "%", "NONE"),
            # P12: duplicate observation rows -> patient counted ONCE
            ("P12", "4548-4", date(2020, 5, 15), "numeric", 6.3, "%", "NONE"),
            ("P12", "4548-4", date(2020, 5, 15), "numeric", 6.3, "%", "NONE"),
            # P13: missing obs_date -> EXCLUDED
            ("P13", "4548-4", None, "numeric", 8.0, "%", "NONE"),
            # P14a/b leap-year boundary
            ("P14a", "4548-4", date(2018, 3, 2), "numeric", 6.4, "%", "NONE"),
            ("P14b", "4548-4", date(2018, 3, 2), "numeric", 6.4, "%", "NONE"),
        ]
        con.execute(
            "CREATE TABLE observations (patient_id VARCHAR, code VARCHAR, obs_date DATE, obs_type VARCHAR, value_numeric DOUBLE, unit_normalized VARCHAR, data_quality_flag VARCHAR)"
        )
        con.executemany("INSERT INTO observations VALUES (?, ?, ?, ?, ?, ?, ?)", observations)
    finally:
        con.close()
    return db_path


def test_rq01_all_14_synthetic_edge_cases(tmp_path: Path) -> None:
    db_path = _build_synthetic_research_db(tmp_path)
    duck_res = run_rq01_duckdb(db_path)
    pd_res = run_rq01_pandas(db_path)
    cmp = compare_rq01_engines(duck_res, pd_res)

    expected_eligible = frozenset({"P01", "P06", "P08", "P09", "P10", "P11", "P12", "P14b"})
    assert duck_res.eligible_patient_ids == expected_eligible
    assert pd_res.eligible_patient_ids == expected_eligible
    assert duck_res.funnel["final_eligible_patients"] == 8
    assert pd_res.funnel["final_eligible_patients"] == 8
    assert cmp["all_checks_match"] is True
    assert duck_res.first_metformin_dates["P09"] == "2019-01-01"
