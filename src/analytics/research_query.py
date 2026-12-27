"""Phase 6 RQ-01 analytics: DuckDB SQL + independent Pandas verification.

All reports produced by this module contain ONLY aggregate counts and safe
metadata — zero patient tokens, zero raw identifiers, and zero individual rows.
"""

from __future__ import annotations

import json
import time
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import duckdb
import pandas as pd

from src.config import (
    DEFAULT_OUTPUT_DIR,
    DIABETES_SNOMED_CODE,
    HBA1C_EXPECTED_UNIT,
    HBA1C_LOINC_CODE,
    HBA1C_THRESHOLD_EXCLUSIVE,
)
from src.logging_setup import get_logger

RQ01_SQL_PATH = Path(__file__).resolve().parent / "rq01.sql"

REQUIRED_RESEARCH_COLUMNS: dict[str, tuple[str, ...]] = {
    "patients": ("patient_id", "age_band_at_cutoff", "is_deceased"),
    "conditions": ("patient_id", "code", "description", "start_date"),
    "medications": (
        "patient_id",
        "code",
        "generic_name",
        "start_date",
        "is_adult_at_start",
        "data_quality_flag",
    ),
    "observations": (
        "patient_id",
        "code",
        "obs_date",
        "obs_type",
        "value_numeric",
        "unit_normalized",
        "data_quality_flag",
    ),
}


@dataclass(frozen=True)
class RQ01EngineResult:
    """Internal result holding aggregate funnel + private-in-memory verification sets."""

    engine: str
    elapsed_seconds: float
    funnel: dict[str, int]
    # Kept strictly in memory for dual-engine comparison; NEVER serialized to reports!
    eligible_patient_ids: frozenset[str]
    first_metformin_dates: dict[str, str]
    adult_eligibility_by_patient: dict[str, bool]

    def public_summary(self) -> dict[str, Any]:
        return {
            "engine": self.engine,
            "elapsed_seconds": round(self.elapsed_seconds, 4),
            "funnel": dict(self.funnel),
        }


def verify_schema_sufficiency(research_db_path: Path) -> dict[str, Any]:
    """Verify clinical_research.duckdb has every field needed to answer RQ-01 without PII."""
    if not research_db_path.exists():
        raise FileNotFoundError(
            f"Research database not found at {research_db_path}. Run Phase 5 ('deidentify') first."
        )
    con = duckdb.connect(str(research_db_path), read_only=True)
    try:
        cols_by_table: dict[str, set[str]] = {}
        for tbl, col in con.execute(
            """
            SELECT table_name, column_name
            FROM information_schema.columns
            WHERE table_schema = 'main'
            """
        ).fetchall():
            cols_by_table.setdefault(str(tbl), set()).add(str(col).lower())

        missing: dict[str, list[str]] = {}
        for tbl, req_cols in REQUIRED_RESEARCH_COLUMNS.items():
            present = cols_by_table.get(tbl, set())
            miss = [c for c in req_cols if c.lower() not in present]
            if miss:
                missing[tbl] = miss

        # Confirm zero birthdate/deathdate/direct-id exposure
        forbidden_present = [
            f"{t}.{c}"
            for t, cols in cols_by_table.items()
            for c in cols
            if c in {"birthdate", "deathdate", "birth_date", "death_date", "ssn", "first", "last", "address"}
        ]
        if missing or forbidden_present:
            raise RuntimeError(
                f"Schema sufficiency check failed: missing={missing}, forbidden_present={forbidden_present}"
            )

        # Confirm foreign key linkage across tables
        fk_orphans: dict[str, int] = {}
        for tbl in ("conditions", "medications", "observations"):
            fk_orphans[tbl] = int(
                con.execute(
                    f"""
                    SELECT count(*) FROM {tbl} c
                    LEFT JOIN patients p ON c.patient_id = p.patient_id
                    WHERE p.patient_id IS NULL
                    """
                ).fetchone()[0]
            )
        if any(v != 0 for v in fk_orphans.values()):
            raise RuntimeError(f"Patient token linkage check failed: orphans={fk_orphans}")

        return {
            "sufficient": True,
            "required_tables_verified": sorted(REQUIRED_RESEARCH_COLUMNS.keys()),
            "forbidden_pii_columns_present": 0,
            "fk_orphans": fk_orphans,
            "age_strategy": "precomputed is_adult_at_start boolean from exact calendar math (no birthdate exposed)",
            "date_strategy": "literal YYYY-MM-DD DATE columns allow strict obs_date > first_metformin_date check",
            "metformin_strategy": "normalized generic_name ingredient token match (handles combination medications)",
        }
    finally:
        con.close()


def _is_metformin_ingredient(generic_name: Any) -> bool:
    """Exact ingredient token match supporting combination drugs separated by '/'."""
    if generic_name is None or (isinstance(generic_name, float) and pd.isna(generic_name)):
        return False
    tokens = [part.strip().lower() for part in str(generic_name).split("/")]
    return "metformin" in tokens


def run_rq01_duckdb(research_db_path: Path) -> RQ01EngineResult:
    """Execute RQ-01 primary analytics via the documented DuckDB SQL query."""
    t0 = time.perf_counter()
    sql_text = RQ01_SQL_PATH.read_text(encoding="utf-8")
    con = duckdb.connect(str(research_db_path), read_only=True)
    try:
        row = con.execute(sql_text).fetchone()
        col_names = [d[0] for d in con.description]
        funnel = {name: int(val) for name, val in zip(col_names, row, strict=True)}

        # Extract internal verification sets (never written to public reports!)
        fm_rows = con.execute(
            """
            WITH met AS (
                SELECT patient_id, start_date, is_adult_at_start
                FROM medications
                WHERE start_date IS NOT NULL
                  AND list_contains(
                        list_transform(string_split(lower(trim(generic_name)), '/'), x -> trim(x)),
                        'metformin'
                      )
            ),
            fm AS (
                SELECT patient_id, MIN(start_date) AS first_metformin_date
                FROM met
                GROUP BY patient_id
            )
            SELECT
                fm.patient_id,
                fm.first_metformin_date::VARCHAR,
                BOOL_OR(met.is_adult_at_start) AS is_adult
            FROM fm
            JOIN met ON met.patient_id = fm.patient_id AND met.start_date = fm.first_metformin_date
            GROUP BY fm.patient_id, fm.first_metformin_date
            """
        ).fetchall()
        first_met_dates = {str(p): str(d) for p, d, _ in fm_rows}
        adult_map = {str(p): bool(a) for p, _, a in fm_rows}

        elig_rows = con.execute(
            """
            WITH dx AS (
                SELECT DISTINCT patient_id FROM conditions
                WHERE code = '44054006' AND start_date IS NOT NULL
            ),
            met AS (
                SELECT patient_id, start_date, is_adult_at_start
                FROM medications
                WHERE start_date IS NOT NULL
                  AND list_contains(
                        list_transform(string_split(lower(trim(generic_name)), '/'), x -> trim(x)),
                        'metformin'
                      )
            ),
            fm AS (
                SELECT patient_id, MIN(start_date) AS first_metformin_date
                FROM met GROUP BY patient_id
            ),
            atm AS (
                SELECT fm.patient_id, fm.first_metformin_date
                FROM fm
                JOIN met ON met.patient_id = fm.patient_id AND met.start_date = fm.first_metformin_date
                JOIN dx ON dx.patient_id = fm.patient_id
                GROUP BY fm.patient_id, fm.first_metformin_date
                HAVING BOOL_OR(met.is_adult_at_start) = TRUE
            )
            SELECT DISTINCT atm.patient_id
            FROM atm
            JOIN observations o ON o.patient_id = atm.patient_id
            WHERE o.code = '4548-4'
              AND o.obs_type = 'numeric'
              AND o.unit_normalized = '%'
              AND o.value_numeric IS NOT NULL
              AND o.value_numeric > 5.7
              AND o.obs_date IS NOT NULL
              AND o.obs_date > atm.first_metformin_date
            """
        ).fetchall()
        eligible_ids = frozenset(str(r[0]) for r in elig_rows)
    finally:
        con.close()

    return RQ01EngineResult(
        engine="duckdb_sql",
        elapsed_seconds=time.perf_counter() - t0,
        funnel=funnel,
        eligible_patient_ids=eligible_ids,
        first_metformin_dates=first_met_dates,
        adult_eligibility_by_patient=adult_map,
    )


def compute_rq01_from_dataframes(
    patients_df: pd.DataFrame,
    conditions_df: pd.DataFrame,
    medications_df: pd.DataFrame,
    observations_df: pd.DataFrame,
) -> RQ01EngineResult:
    """Independent pure-Pandas implementation of RQ-01 clinical rules."""
    t0 = time.perf_counter()

    total_patients = int(patients_df["patient_id"].nunique())

    # Stage 1: Type 2 diabetes (SNOMED 44054006, valid start_date)
    dx_start = pd.to_datetime(conditions_df["start_date"], errors="coerce")
    dx_mask = (conditions_df["code"].astype(str) == DIABETES_SNOMED_CODE) & dx_start.notna()
    t2d_ids = set(conditions_df.loc[dx_mask, "patient_id"].astype(str))

    # Stage 2: Metformin ingredient match (handles combination drugs)
    med_start = pd.to_datetime(medications_df["start_date"], errors="coerce")
    is_met = medications_df["generic_name"].map(_is_metformin_ingredient)
    met_df = medications_df.loc[is_met & med_start.notna(), ["patient_id", "is_adult_at_start"]].copy()
    met_df["patient_id"] = met_df["patient_id"].astype(str)
    met_df["start_date"] = med_start.loc[met_df.index].dt.date
    met_df["is_adult_at_start"] = met_df["is_adult_at_start"].astype(bool)

    # Stage 3: Earliest metformin START date per patient
    if met_df.empty:
        first_met_dates: dict[str, str] = {}
        adult_map: dict[str, bool] = {}
        met_ids: set[str] = set()
        t2d_met_ids: set[str] = set()
        adult_t2d_met_df = pd.DataFrame(columns=["patient_id", "first_metformin_date"])
    else:
        fm_series = met_df.groupby("patient_id")["start_date"].min()
        first_met_dates = {pid: d.isoformat() for pid, d in fm_series.items()}
        met_ids = set(first_met_dates.keys())

        # Resolve age eligibility strictly on that earliest start date
        fm_df = fm_series.reset_index().rename(columns={"start_date": "first_metformin_date"})
        on_first = met_df.merge(
            fm_df,
            left_on=["patient_id", "start_date"],
            right_on=["patient_id", "first_metformin_date"],
            how="inner",
        )
        adult_series = on_first.groupby("patient_id")["is_adult_at_start"].any()
        adult_map = {str(pid): bool(val) for pid, val in adult_series.items()}

        t2d_met_ids = met_ids & t2d_ids
        adult_t2d_met_ids = {pid for pid in t2d_met_ids if adult_map.get(pid, False)}
        adult_t2d_met_df = fm_df.loc[fm_df["patient_id"].isin(adult_t2d_met_ids)].copy()

    # Stage 5: Valid HbA1c observations (numeric, %, non-null value & date)
    obs_date = pd.to_datetime(observations_df["obs_date"], errors="coerce")
    obs_val = pd.to_numeric(observations_df["value_numeric"], errors="coerce")
    valid_a1c_mask = (
        (observations_df["code"].astype(str) == HBA1C_LOINC_CODE)
        & (observations_df["obs_type"].astype(str).str.lower() == "numeric")
        & (observations_df["unit_normalized"].astype(str) == HBA1C_EXPECTED_UNIT)
        & obs_val.notna()
        & obs_date.notna()
    )
    a1c_df = pd.DataFrame(
        {
            "patient_id": observations_df.loc[valid_a1c_mask, "patient_id"].astype(str),
            "obs_date": obs_date.loc[valid_a1c_mask].dt.date,
            "value_numeric": obs_val.loc[valid_a1c_mask],
        }
    )

    # Stage 6: Match observations strictly AFTER first metformin calendar day
    if adult_t2d_met_df.empty or a1c_df.empty:
        any_after_ids: set[str] = set()
        eligible_ids: set[str] = set()
        qualifying_obs_count = 0
    else:
        merged = a1c_df.merge(adult_t2d_met_df, on="patient_id", how="inner")
        after_df = merged.loc[merged["obs_date"] > merged["first_metformin_date"]]
        any_after_ids = set(after_df["patient_id"].astype(str))
        gt_df = after_df.loc[after_df["value_numeric"] > HBA1C_THRESHOLD_EXCLUSIVE]
        eligible_ids = set(gt_df["patient_id"].astype(str))
        qualifying_obs_count = int(len(gt_df))

    funnel = {
        "total_patients": total_patients,
        "t2d_patients": len(t2d_ids),
        "metformin_patients": len(met_ids),
        "t2d_and_metformin_patients": len(t2d_met_ids),
        "adult_t2d_metformin_patients": int(len(adult_t2d_met_df)),
        "adult_t2d_metformin_any_hba1c_after": len(any_after_ids),
        "final_eligible_patients": len(eligible_ids),
        "qualifying_hba1c_observations": qualifying_obs_count,
    }
    return RQ01EngineResult(
        engine="pandas_independent",
        elapsed_seconds=time.perf_counter() - t0,
        funnel=funnel,
        eligible_patient_ids=frozenset(eligible_ids),
        first_metformin_dates=first_met_dates,
        adult_eligibility_by_patient=adult_map,
    )


def run_rq01_pandas(research_db_path: Path) -> RQ01EngineResult:
    """Load researcher tables into Pandas DataFrames and compute RQ-01 independently."""
    con = duckdb.connect(str(research_db_path), read_only=True)
    try:
        patients_df = con.execute("SELECT patient_id FROM patients").fetchdf()
        conditions_df = con.execute(
            "SELECT patient_id, code, start_date FROM conditions WHERE code = '44054006'"
        ).fetchdf()
        medications_df = con.execute(
            "SELECT patient_id, code, generic_name, start_date, is_adult_at_start FROM medications"
        ).fetchdf()
        observations_df = con.execute(
            "SELECT patient_id, code, obs_date, obs_type, value_numeric, unit_normalized FROM observations WHERE code = '4548-4'"
        ).fetchdf()
    finally:
        con.close()
    return compute_rq01_from_dataframes(patients_df, conditions_df, medications_df, observations_df)


def compare_rq01_engines(
    duck_res: RQ01EngineResult,
    pd_res: RQ01EngineResult,
) -> dict[str, Any]:
    """Compare DuckDB and Pandas results strictly (counts + internal set equality)."""
    funnel_matches = duck_res.funnel == pd_res.funnel
    final_count_matches = (
        duck_res.funnel["final_eligible_patients"] == pd_res.funnel["final_eligible_patients"]
    )
    patient_set_matches = duck_res.eligible_patient_ids == pd_res.eligible_patient_ids
    first_dates_match = duck_res.first_metformin_dates == pd_res.first_metformin_dates
    adult_flags_match = duck_res.adult_eligibility_by_patient == pd_res.adult_eligibility_by_patient

    all_match = all(
        [
            funnel_matches,
            final_count_matches,
            patient_set_matches,
            first_dates_match,
            adult_flags_match,
        ]
    )
    return {
        "all_checks_match": all_match,
        "final_count_matches": final_count_matches,
        "eligible_patient_set_matches": patient_set_matches,
        "intermediate_funnel_matches": funnel_matches,
        "first_metformin_dates_match": first_dates_match,
        "age_eligibility_matches": adult_flags_match,
        "set_symmetric_difference_size": len(
            duck_res.eligible_patient_ids ^ pd_res.eligible_patient_ids
        ),
    }


def compute_sensitivity_metrics(research_db_path: Path) -> dict[str, Any]:
    """Compute boundary and sensitivity statistics (aggregate only, zero tokens)."""
    con = duckdb.connect(str(research_db_path), read_only=True)
    try:
        # Compare RxNorm code 860975 vs generic ingredient matching
        code_860975_pats = int(
            con.execute("SELECT COUNT(DISTINCT patient_id) FROM medications WHERE code = '860975'").fetchone()[0]
        )
        generic_met_pats = int(
            con.execute(
                """
                SELECT COUNT(DISTINCT patient_id) FROM medications
                WHERE list_contains(list_transform(string_split(lower(trim(generic_name)), '/'), x -> trim(x)), 'metformin')
                """
            ).fetchone()[0]
        )
        combo_met_rows = int(
            con.execute(
                """
                SELECT COUNT(*) FROM medications
                WHERE contains(generic_name, '/')
                  AND list_contains(list_transform(string_split(lower(trim(generic_name)), '/'), x -> trim(x)), 'metformin')
                """
            ).fetchone()[0]
        )

        # Boundary checks inside adult T2D + metformin cohort
        boundary = con.execute(
            """
            WITH dx AS (
                SELECT DISTINCT patient_id FROM conditions
                WHERE code = '44054006' AND start_date IS NOT NULL
            ),
            met AS (
                SELECT patient_id, start_date, is_adult_at_start, data_quality_flag
                FROM medications
                WHERE start_date IS NOT NULL
                  AND list_contains(list_transform(string_split(lower(trim(generic_name)), '/'), x -> trim(x)), 'metformin')
            ),
            fm AS (
                SELECT patient_id, MIN(start_date) AS first_metformin_date
                FROM met GROUP BY patient_id
            ),
            atm AS (
                SELECT fm.patient_id, fm.first_metformin_date
                FROM fm
                JOIN met ON met.patient_id = fm.patient_id AND met.start_date = fm.first_metformin_date
                JOIN dx ON dx.patient_id = fm.patient_id
                GROUP BY fm.patient_id, fm.first_metformin_date
                HAVING BOOL_OR(met.is_adult_at_start) = TRUE
            )
            SELECT
                (SELECT COUNT(*) FROM atm JOIN observations o ON o.patient_id = atm.patient_id
                 WHERE o.code='4548-4' AND o.obs_type='numeric' AND o.unit_normalized='%'
                   AND o.value_numeric = 5.7 AND o.obs_date > atm.first_metformin_date) AS obs_exactly_5_7_after,
                (SELECT COUNT(*) FROM atm JOIN observations o ON o.patient_id = atm.patient_id
                 WHERE o.code='4548-4' AND o.obs_type='numeric' AND o.unit_normalized='%'
                   AND o.value_numeric > 5.7 AND o.obs_date = atm.first_metformin_date) AS obs_gt_5_7_same_day,
                (SELECT COUNT(DISTINCT atm.patient_id) FROM atm JOIN observations o ON o.patient_id = atm.patient_id
                 WHERE o.code='4548-4' AND o.obs_type='numeric' AND o.unit_normalized='%'
                   AND o.value_numeric >= 5.7 AND o.obs_date > atm.first_metformin_date) AS patients_ge_5_7_after,
                (SELECT COUNT(DISTINCT atm.patient_id) FROM atm JOIN observations o ON o.patient_id = atm.patient_id
                 WHERE o.code='4548-4' AND o.obs_type='numeric' AND o.unit_normalized='%'
                   AND o.value_numeric > 5.7 AND o.obs_date >= atm.first_metformin_date) AS patients_gt_5_7_on_or_after,
                (SELECT COUNT(*) FROM met WHERE data_quality_flag <> 'NONE') AS metformin_post_death_flagged_rows,
                (SELECT COUNT(*) FROM observations WHERE code='4548-4' AND data_quality_flag <> 'NONE') AS hba1c_post_death_flagged_rows,
                (SELECT COUNT(*) FROM conditions WHERE code='44054006' AND start_date IS NULL) AS t2d_missing_start_date_rows,
                (SELECT COUNT(*) FROM medications WHERE start_date IS NULL) AS med_missing_start_date_rows,
                (SELECT COUNT(*) FROM observations WHERE code='4548-4' AND obs_date IS NULL) AS hba1c_missing_obs_date_rows
            """
        ).fetchone()

        return {
            "metformin_code_860975_patients": code_860975_pats,
            "metformin_generic_ingredient_patients": generic_met_pats,
            "metformin_combination_rows": combo_met_rows,
            "hba1c_obs_exactly_5_7_after_start": int(boundary[0]),
            "hba1c_obs_gt_5_7_same_day": int(boundary[1]),
            "patients_if_threshold_were_gte_5_7": int(boundary[2]),
            "patients_if_same_day_were_included": int(boundary[3]),
            "metformin_post_death_flagged_rows": int(boundary[4]),
            "hba1c_post_death_flagged_rows": int(boundary[5]),
            "t2d_missing_start_date_rows": int(boundary[6]),
            "med_missing_start_date_rows": int(boundary[7]),
            "hba1c_missing_obs_date_rows": int(boundary[8]),
        }
    finally:
        con.close()


def _render_markdown_report(report: dict[str, Any]) -> str:
    f = report["duckdb_sql"]["funnel"]
    cmp = report["dual_engine_comparison"]
    sens = report["sensitivity_and_boundaries"]
    return "\n".join(
        [
            "# RQ-01 Analytics & Independent Verification Report",
            "",
            f"- **Generated (UTC):** {report['generated_at_utc']}",
            f"- **Research DB:** `clinical_research.duckdb` (de-identified, read-only)",
            f"- **Dual-Engine Match:** `{'PASS' if cmp['all_checks_match'] else 'FAIL'}`",
            "",
            "## 1. Research Question & Answer",
            "",
            "> How many patients were aged 18 or older when they started metformin, had type 2 diabetes, and had at least one HbA1c result strictly greater than 5.7% on a calendar day after their first metformin date?",
            "",
            f"### Final Answer: **{f['final_eligible_patients']}** distinct patients",
            "",
            "## 2. Cohort Funnel (Aggregate Only)",
            "",
            "| Stage | Count |",
            "|---|---:|",
            f"| Total patients in researcher DB | {f['total_patients']:,} |",
            f"| Type 2 diabetes (`44054006`) | {f['t2d_patients']:,} |",
            f"| Metformin (generic ingredient match) | {f['metformin_patients']:,} |",
            f"| Both type 2 diabetes AND metformin | {f['t2d_and_metformin_patients']:,} |",
            f"| Age >= 18 on first metformin START date | {f['adult_t2d_metformin_patients']:,} |",
            f"| Any valid HbA1c (`4548-4`, `%`) strictly after first metformin | {f['adult_t2d_metformin_any_hba1c_after']:,} |",
            f"| **HbA1c > 5.7% strictly after first metformin (Final)** | **{f['final_eligible_patients']:,}** |",
            f"| Total qualifying HbA1c observations | {f['qualifying_hba1c_observations']:,} |",
            "",
            "## 3. Dual-Engine Verification",
            "",
            "| Check | Status |",
            "|---|---|",
            f"| DuckDB SQL runtime | {report['duckdb_sql']['elapsed_seconds']} s |",
            f"| Independent Pandas runtime | {report['pandas_independent']['elapsed_seconds']} s |",
            f"| Final count match | `{cmp['final_count_matches']}` |",
            f"| Eligible patient-token set match (in memory) | `{cmp['eligible_patient_set_matches']}` |",
            f"| Intermediate funnel counts match | `{cmp['intermediate_funnel_matches']}` |",
            f"| First metformin dates match | `{cmp['first_metformin_dates_match']}` |",
            f"| Age eligibility flags match | `{cmp['age_eligibility_matches']}` |",
            "",
            "## 4. Sensitivity & Boundary Checks",
            "",
            "| Metric | Count |",
            "|---|---:|",
            f"| Metformin patients via RxNorm `860975` | {sens['metformin_code_860975_patients']:,} |",
            f"| Metformin patients via generic ingredient match | {sens['metformin_generic_ingredient_patients']:,} |",
            f"| Combination metformin medication rows | {sens['metformin_combination_rows']:,} |",
            f"| HbA1c observations exactly `5.7%` after start | {sens['hba1c_obs_exactly_5_7_after_start']:,} |",
            f"| HbA1c observations `> 5.7%` on same calendar day | {sens['hba1c_obs_gt_5_7_same_day']:,} |",
            f"| Patients if threshold were `>= 5.7%` | {sens['patients_if_threshold_were_gte_5_7']:,} |",
            f"| Patients if same-day HbA1c were included | {sens['patients_if_same_day_were_included']:,} |",
            f"| Post-death flagged metformin rows | {sens['metformin_post_death_flagged_rows']:,} |",
            f"| Post-death flagged HbA1c rows | {sens['hba1c_post_death_flagged_rows']:,} |",
            "",
            "## 5. Limitations & Non-Causal Note",
            "",
            "- Strictly greater than `5.7%` follows the specification (ADA prediabetes cutoff; exact `5.7` excluded).",
            "- Same-day HbA1c tests are excluded because timestamp order relative to prescription initiation cannot be assumed from calendar dates alone.",
            "- Post-death flagged records (`POST_DEATH_TIMEZONE_BOUNDARY`) are retained and tracked transparently; no silent drops occur.",
            "- Missing/invalid clinical dates are excluded by Phase 3 validation and explicit `IS NOT NULL` guards.",
            "- This is a descriptive count from synthetic observational records (**Coherent Data Set**); no causal inference about metformin efficacy is made.",
            "",
        ]
    )


def run_rq01_pipeline(output_dir: Path = DEFAULT_OUTPUT_DIR) -> dict[str, Any]:
    """Run sufficiency check, DuckDB + Pandas RQ-01, sensitivity checks, and emit reports."""
    output_dir = Path(output_dir).resolve()
    research_db_path = output_dir / "research" / "clinical_research.duckdb"
    reports_dir = output_dir / "reports"
    logs_dir = output_dir / "logs"
    reports_dir.mkdir(parents=True, exist_ok=True)
    logs_dir.mkdir(parents=True, exist_ok=True)

    logger = get_logger("cdp.analytics", log_file=logs_dir / "pipeline.jsonl")

    sufficiency = verify_schema_sufficiency(research_db_path)
    duck_res = run_rq01_duckdb(research_db_path)
    pd_res = run_rq01_pandas(research_db_path)
    comparison = compare_rq01_engines(duck_res, pd_res)
    sensitivity = compute_sensitivity_metrics(research_db_path)

    if not comparison["all_checks_match"]:
        raise RuntimeError(f"RQ-01 dual-engine mismatch detected: {comparison}")

    report: dict[str, Any] = {
        "research_question_id": "RQ-01",
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "schema_sufficiency": sufficiency,
        "clinical_definitions": {
            "diabetes_snomed_code": DIABETES_SNOMED_CODE,
            "hba1c_loinc_code": HBA1C_LOINC_CODE,
            "hba1c_unit": HBA1C_EXPECTED_UNIT,
            "hba1c_operator": ">",
            "hba1c_threshold": HBA1C_THRESHOLD_EXCLUSIVE,
            "metformin_matching": "normalized generic ingredient token (includes combination medications)",
            "timing_rule": "obs_date > first_metformin_date (strictly later calendar day)",
            "age_rule": "exact completed calendar years >= 18 on first_metformin_date",
        },
        "final_eligible_patients": duck_res.funnel["final_eligible_patients"],
        "duckdb_sql": duck_res.public_summary(),
        "pandas_independent": pd_res.public_summary(),
        "dual_engine_comparison": comparison,
        "sensitivity_and_boundaries": sensitivity,
        "limitations": [
            "Threshold strictly > 5.7% excludes exact 5.7% observations per clinical specification.",
            "Same-day HbA1c observations are excluded because calendar dates do not establish pre- vs post-dose order.",
            "Missing or invalid clinical dates are rejected during ingestion or filtered with IS NOT NULL guards.",
            "Post-death timezone-boundary records are retained and explicitly flagged rather than silently removed.",
            "Descriptive observational count only; zero causal claims about metformin effectiveness.",
        ],
    }

    json_path = reports_dir / "rq01_analytics_report.json"
    md_path = reports_dir / "rq01_analytics_report.md"
    json_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    md_path.write_text(_render_markdown_report(report), encoding="utf-8")

    logger.info(
        "phase6_rq01_complete",
        extra={
            "final_eligible_patients": duck_res.funnel["final_eligible_patients"],
            "dual_engine_match": comparison["all_checks_match"],
            "duckdb_seconds": round(duck_res.elapsed_seconds, 4),
            "pandas_seconds": round(pd_res.elapsed_seconds, 4),
        },
    )
    return report
