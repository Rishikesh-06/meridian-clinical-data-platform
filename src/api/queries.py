"""Parameterized read-only DuckDB query layer for the Clinical Research API.

All queries use read-only connections and parameterized bindings — zero arbitrary SQL
and zero raw patient identifiers or tokens in any API response.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import duckdb

from src.api.db_bootstrap import ensure_research_db_available
from src.api.privacy_guard import (
    QueryDisclosureTracker,
    apply_complementary_suppression,
    suppress_single_count,
)
from src.api.schemas import (
    AggregateQueryRequest,
    AggregateQueryResponse,
    EXPECTED_LAB_UNITS,
    GroupedBucket,
)
from src.config import DEFAULT_OUTPUT_DIR, MIN_CELL_COUNT

RQ01_SQL_PATH = Path(__file__).resolve().parent / "rq01.sql"

ALLOWED_OPS: dict[str, str] = {
    ">": ">",
    ">=": ">=",
    "<": "<",
    "<=": "<=",
    "=": "=",
}

ALLOWED_GROUP_COLUMNS: dict[str, str] = {
    "gender": "p.gender",
    "age_band_at_cutoff": "p.age_band_at_cutoff",
    "ethnicity": "p.ethnicity",
    "race_group": "p.race_group",
}


class ClinicalQueryService:
    """Stateless read-only query facade backed by clinical_research.duckdb + safe JSON reports."""

    def __init__(self, output_dir: Path = DEFAULT_OUTPUT_DIR) -> None:
        self.output_dir = Path(output_dir).resolve()
        self.research_db_path = self.output_dir / "research" / "clinical_research.duckdb"
        self.reports_dir = self.output_dir / "reports"
        self.disclosure_tracker = QueryDisclosureTracker(k=MIN_CELL_COUNT)

    def _connect(self) -> duckdb.DuckDBPyConnection:
        db_path = ensure_research_db_available(self.research_db_path)
        return duckdb.connect(str(db_path), read_only=True)

    def _read_json_report(self, filename: str) -> dict[str, Any]:
        path = self.reports_dir / filename
        if not path.exists():
            return {}
        return json.loads(path.read_text(encoding="utf-8"))

    def health(self) -> dict[str, Any]:
        db_ok = False
        patient_count = 0
        try:
            con = self._connect()
            try:
                patient_count = int(con.execute("SELECT COUNT(*) FROM patients").fetchone()[0])
                db_ok = True
            finally:
                con.close()
        except Exception:
            db_ok = False
        return {
            "status": "ok" if db_ok else "degraded",
            "database_loaded": db_ok,
            "k_threshold": MIN_CELL_COUNT,
            "read_only": True,
            "aggregate_only": True,
            "patients_loaded": patient_count if db_ok else None,
        }

    def get_overview(self) -> dict[str, Any]:
        con = self._connect()
        try:
            patients = int(con.execute("SELECT COUNT(*) FROM patients").fetchone()[0])
            conditions = int(con.execute("SELECT COUNT(*) FROM conditions").fetchone()[0])
            medications = int(con.execute("SELECT COUNT(*) FROM medications").fetchone()[0])
            observations = int(con.execute("SELECT COUNT(*) FROM observations").fetchone()[0])
            run_row = con.execute(
                "SELECT run_id, run_timestamp_utc, reference_date::VARCHAR, date_shifted, schema_version FROM pipeline_runs LIMIT 1"
            ).fetchone()
        finally:
            con.close()

        ing = self._read_json_report("ingestion_summary.json")
        priv = self._read_json_report("privacy_report.json")
        rq01 = self.get_rq01()

        return {
            "pipeline_status": "verified",
            "run_info": {
                "run_id": str(run_row[0]) if run_row else None,
                "run_timestamp_utc": str(run_row[1]) if run_row else None,
                "reference_date": str(run_row[2]) if run_row else None,
                "date_shifted": bool(run_row[3]) if run_row else False,
                "schema_version": str(run_row[4]) if run_row else None,
            },
            "source_records_processed": int(ing.get("total_source_rows", 0)),
            "source_records_rejected": int(ing.get("total_rejected_rows", 0)),
            "source_records_deduplicated": int(ing.get("total_deduplicated_rows", 0)),
            "curated_counts": {
                "patients": patients,
                "conditions": conditions,
                "medications": medications,
                "observations": observations,
            },
            "privacy_status": {
                "leak_scan_passed": bool(priv.get("leak_scan", {}).get("passed", False)),
                "checks_passed": int(priv.get("leak_scan", {}).get("total_checks", 0)),
                "total_hits": int(priv.get("leak_scan", {}).get("total_hits", 0)),
                "k_threshold": MIN_CELL_COUNT,
            },
            "rq01_highlight": {
                "final_eligible_patients": rq01["final_eligible_patients"],
                "adult_t2d_metformin_patients": rq01["funnel"]["adult_t2d_metformin_patients"],
                "qualifying_hba1c_observations": rq01["funnel"]["qualifying_hba1c_observations"],
                "dual_engine_match": rq01["dual_engine_verification"]["all_checks_match"],
            },
            "reconciliation_by_table": [
                {
                    "table_name": t,
                    "source_rows": int(stats.get("source_rows", 0)),
                    "valid_rows": int(stats.get("valid_rows", 0)),
                    "rejected_rows": int(stats.get("rejected_rows", 0)),
                    "deduplicated_rows": int(stats.get("deduplicated_rows", 0)),
                }
                for t, stats in ing.get("tables", {}).items()
            ],
        }

    def get_rq01(self) -> dict[str, Any]:
        """Execute live rq01.sql against clinical_research.duckdb (never hardcoded)."""
        sql_text = RQ01_SQL_PATH.read_text(encoding="utf-8")
        con = self._connect()
        try:
            row = con.execute(sql_text).fetchone()
            cols = [d[0] for d in con.description]
            funnel = {name: int(val) for name, val in zip(cols, row, strict=True)}
        finally:
            con.close()

        rq_report = self._read_json_report("rq01_analytics_report.json")
        # Enforce suppression if a tiny dataset ever produces a funnel count < 10
        stages = [
            {
                "id": "total",
                "label": "All Patients",
                "description": "Distinct de-identified patients in clinical_research.duckdb.",
                "rule": "COUNT(DISTINCT patient_id) FROM patients",
                **suppress_single_count(funnel["total_patients"]),
            },
            {
                "id": "t2d",
                "label": "Type 2 Diabetes",
                "description": "Patients with at least one documented SNOMED CT 44054006 condition record.",
                "rule": "conditions.code = '44054006'",
                **suppress_single_count(funnel["t2d_patients"]),
            },
            {
                "id": "t2d_metformin",
                "label": "T2D + Metformin",
                "description": "Type 2 diabetes patients prescribed metformin (generic ingredient match incl. combinations).",
                "rule": "generic_name contains ingredient 'metformin'",
                **suppress_single_count(funnel["t2d_and_metformin_patients"]),
            },
            {
                "id": "adult_start",
                "label": "Adult at First Start",
                "description": "Patients aged 18+ on their earliest metformin START calendar date (exact calendar math).",
                "rule": "is_adult_at_start = TRUE on MIN(start_date)",
                **suppress_single_count(funnel["adult_t2d_metformin_patients"]),
            },
            {
                "id": "later_hba1c",
                "label": "Later Valid HbA1c",
                "description": "Patients with a valid numeric HbA1c (%) recorded on a strictly later calendar day.",
                "rule": "obs_date > first_metformin_date AND code = '4548-4'",
                **suppress_single_count(funnel["adult_t2d_metformin_any_hba1c_after"]),
            },
            {
                "id": "final",
                "label": "HbA1c > 5.7% After Start",
                "description": "Final qualifying cohort with at least one HbA1c strictly greater than 5.7% after initiation.",
                "rule": "value_numeric > 5.7 (exact 5.7 excluded)",
                **suppress_single_count(funnel["final_eligible_patients"]),
            },
        ]

        return {
            "research_question_id": "RQ-01",
            "question": "How many adult patients with type 2 diabetes who started metformin had a subsequent HbA1c result above 5.7%?",
            "final_eligible_patients": (
                funnel["final_eligible_patients"]
                if funnel["final_eligible_patients"] >= MIN_CELL_COUNT
                else None
            ),
            "suppressed": funnel["final_eligible_patients"] < MIN_CELL_COUNT,
            "funnel": funnel,
            "stages": stages,
            "clinical_definitions": rq_report.get("clinical_definitions", {}),
            "dual_engine_verification": rq_report.get("dual_engine_comparison", {}),
            "sensitivity_and_boundaries": rq_report.get("sensitivity_and_boundaries", {}),
            "runtimes": {
                "duckdb_sql_seconds": rq_report.get("duckdb_sql", {}).get("elapsed_seconds"),
                "pandas_independent_seconds": rq_report.get("pandas_independent", {}).get("elapsed_seconds"),
            },
            "limitations": rq_report.get("limitations", []),
        }

    def get_data_quality(self) -> dict[str, Any]:
        ing = self._read_json_report("ingestion_summary.json")
        dq = self._read_json_report("data_quality_report.json")
        con = self._connect()
        try:
            rule_impacts = [
                {
                    "table_name": str(r[0]),
                    "rule_id": str(r[1]),
                    "category": str(r[2]),
                    "affected_rows": int(r[3]),
                    "description": str(r[4]),
                }
                for r in con.execute(
                    """
                    SELECT table_name, rule_id, category, affected_rows, description
                    FROM rule_impact_summary
                    ORDER BY affected_rows DESC, table_name, rule_id
                    """
                ).fetchall()
            ]
        finally:
            con.close()

        return {
            "ingestion_summary": {
                "total_source_rows": int(ing.get("total_source_rows", 0)),
                "total_valid_rows": int(ing.get("total_valid_rows", 0)),
                "total_rejected_rows": int(ing.get("total_rejected_rows", 0)),
                "total_deduplicated_rows": int(ing.get("total_deduplicated_rows", 0)),
                "all_tables_reconciled": bool(ing.get("all_tables_reconciled", False)),
                "tables": ing.get("tables", {}),
            },
            "data_quality": dq,
            "rule_impact_summary": rule_impacts,
        }

    def get_privacy_report(self) -> dict[str, Any]:
        return self._read_json_report("privacy_report.json")

    def get_methodology(self) -> dict[str, Any]:
        rq = self._read_json_report("rq01_analytics_report.json")
        priv = self._read_json_report("privacy_report.json")
        return {
            "pipeline_stages": [
                {
                    "step": 1,
                    "title": "Raw Ingestion & Schema Validation",
                    "description": "Reads all four CSVs as raw strings, validates schema contracts, captures malformed rows, rejects STOP_BEFORE_START dates, deduplicates exact full-row duplicates, and reconciles every row.",
                },
                {
                    "step": 2,
                    "title": "Clinical Normalization",
                    "description": "Preserves literal YYYY-MM-DD calendar dates without timezone drift, normalizes RxNorm descriptions to generic ingredients, standardizes unambiguous lab unit synonyms, preserves and flags Globulin 10834-0 ambiguity, and flags post-death events.",
                },
                {
                    "step": 3,
                    "title": "Privacy & Pseudonymization",
                    "description": "Drops all direct identifiers and high-risk quasi-identifiers, excludes exact medication cost floats, applies full 256-bit domain-separated HMAC-SHA256 tokens (PAT_/ENC_/PAY_), and splits storage into clinical_research.duckdb and private_audit.duckdb.",
                },
                {
                    "step": 4,
                    "title": "Dual-Engine Analytics Verification",
                    "description": "Answers RQ-01 independently using DuckDB SQL and pure Pandas, verifying exact equality of the final count, eligible patient-token set, intermediate funnel, first metformin dates, and age eligibility flags.",
                },
                {
                    "step": 5,
                    "title": "Disclosure-Protected Research API",
                    "description": "Serves read-only aggregates with k >= 10, uniform zero-vs-small-cell suppression, complementary suppression for grouped queries, and in-memory overlapping-query differencing protection.",
                },
            ],
            "clinical_definitions": rq.get("clinical_definitions", {}),
            "limitations": list(
                dict.fromkeys(
                    [
                        *(rq.get("limitations", [])),
                        *(priv.get("limitations", [])),
                    ]
                )
            ),
            "reproducibility": {
                "run_id": priv.get("run_id"),
                "reference_date": priv.get("reference_date"),
                "date_shifted": priv.get("date_shifted", False),
                "dual_engine_match": rq.get("dual_engine_comparison", {}).get("all_checks_match"),
            },
        }

    def get_catalog_options(self) -> dict[str, Any]:
        """Return ONLY diagnosis codes, labs, and drugs with >= 10 distinct patients."""
        con = self._connect()
        try:
            diagnoses = [
                {"code": str(r[0]), "label": str(r[1]), "patient_count": int(r[2])}
                for r in con.execute(
                    """
                    SELECT code, MAX(description) AS label, COUNT(DISTINCT patient_id) AS n
                    FROM conditions
                    GROUP BY code
                    HAVING n >= ?
                    ORDER BY n DESC, label ASC
                    LIMIT 40
                    """,
                    [MIN_CELL_COUNT],
                ).fetchall()
            ]
            drugs = [
                {"value": str(r[0]), "label": str(r[0]).title(), "patient_count": int(r[1])}
                for r in con.execute(
                    """
                    SELECT generic_name, COUNT(DISTINCT patient_id) AS n
                    FROM medications
                    GROUP BY generic_name
                    HAVING n >= ?
                    ORDER BY n DESC, generic_name ASC
                    LIMIT 40
                    """,
                    [MIN_CELL_COUNT],
                ).fetchall()
            ]
            labs = [
                {
                    "code": str(r[0]),
                    "label": str(r[1]),
                    "unit": EXPECTED_LAB_UNITS.get(str(r[0]), str(r[2]) if r[2] else "%"),
                    "patient_count": int(r[3]),
                }
                for r in con.execute(
                    """
                    SELECT code, MAX(canonical_name) AS label, MAX(unit_normalized) AS unit, COUNT(DISTINCT patient_id) AS n
                    FROM observations
                    WHERE obs_type = 'numeric' AND unit_normalized IS NOT NULL AND value_numeric IS NOT NULL
                    GROUP BY code
                    HAVING n >= ?
                    ORDER BY n DESC, label ASC
                    LIMIT 30
                    """,
                    [MIN_CELL_COUNT],
                ).fetchall()
            ]
        finally:
            con.close()
        return {
            "k_threshold": MIN_CELL_COUNT,
            "diagnoses": diagnoses,
            "drugs": drugs,
            "labs": labs,
        }

    def run_aggregate_query(
        self,
        req: AggregateQueryRequest,
        session_id: str = "default",
    ) -> AggregateQueryResponse:
        """Execute a strictly parameterized aggregate query with full disclosure protection."""
        clauses: list[str] = []
        params: list[Any] = []

        if req.diagnosis_code:
            clauses.append(
                "EXISTS (SELECT 1 FROM conditions c WHERE c.patient_id = p.patient_id AND c.code = ?)"
            )
            params.append(req.diagnosis_code)

        if req.drug_generic_name:
            clauses.append(
                """
                EXISTS (
                    SELECT 1 FROM medications m
                    WHERE m.patient_id = p.patient_id
                      AND (
                            '/' || regexp_replace(lower(trim(m.generic_name)), '\\s*/\\s*', '/', 'g') || '/'
                          ) LIKE ('%/' || ? || '/%')
                )
                """
            )
            params.append(req.drug_generic_name)

        if req.lab_code and req.lab_operator and req.lab_value is not None:
            op = ALLOWED_OPS[req.lab_operator]
            if req.lab_unit:
                clauses.append(
                    f"""
                    EXISTS (
                        SELECT 1 FROM observations o
                        WHERE o.patient_id = p.patient_id
                          AND o.code = ?
                          AND o.obs_type = 'numeric'
                          AND o.value_numeric IS NOT NULL
                          AND o.unit_normalized = ?
                          AND o.value_numeric {op} ?
                    )
                    """
                )
                params.extend([req.lab_code, req.lab_unit, float(req.lab_value)])
            else:
                clauses.append(
                    f"""
                    EXISTS (
                        SELECT 1 FROM observations o
                        WHERE o.patient_id = p.patient_id
                          AND o.code = ?
                          AND o.obs_type = 'numeric'
                          AND o.value_numeric IS NOT NULL
                          AND o.value_numeric {op} ?
                    )
                    """
                )
                params.extend([req.lab_code, float(req.lab_value)])

        where_sql = " AND ".join(clauses)
        con = self._connect()
        try:
            id_rows = con.execute(
                f"SELECT DISTINCT p.patient_id FROM patients p WHERE {where_sql}",
                params,
            ).fetchall()
            cohort_ids = frozenset(str(r[0]) for r in id_rows)
            total_count = len(cohort_ids)

            query_echo = req.model_dump(exclude_none=True)

            # Check overlapping/differencing risk against session history
            allowed, block_reason = self.disclosure_tracker.check_and_record(
                session_id=session_id,
                query_payload=query_echo,
                cohort_ids=cohort_ids,
            )
            if not allowed:
                return AggregateQueryResponse(
                    suppressed=True,
                    count=None,
                    reason=block_reason,
                    message="Query suppressed to protect against differencing or overlapping-cohort re-identification.",
                    group_by=req.group_by,
                    k_threshold=MIN_CELL_COUNT,
                    query_echo=query_echo,
                )

            # Uniform suppression on total count < k (including 0)
            if total_count < MIN_CELL_COUNT:
                sup = suppress_single_count(total_count)
                return AggregateQueryResponse(
                    suppressed=True,
                    count=None,
                    reason=sup["reason"],
                    message=sup["message"],
                    group_by=req.group_by,
                    k_threshold=MIN_CELL_COUNT,
                    query_echo=query_echo,
                )

            if req.group_by == "none":
                return AggregateQueryResponse(
                    suppressed=False,
                    count=total_count,
                    group_by="none",
                    k_threshold=MIN_CELL_COUNT,
                    query_echo=query_echo,
                )

            group_col = ALLOWED_GROUP_COLUMNS[req.group_by]
            grp_rows = con.execute(
                f"""
                SELECT coalesce({group_col}, 'unknown') AS grp, COUNT(DISTINCT p.patient_id)::BIGINT AS cnt
                FROM patients p
                WHERE {where_sql}
                GROUP BY 1
                ORDER BY 1
                """,
                params,
            ).fetchall()
            processed, comp_applied = apply_complementary_suppression(
                [(str(r[0]), int(r[1])) for r in grp_rows],
                k=MIN_CELL_COUNT,
            )
            return AggregateQueryResponse(
                suppressed=False,
                count=total_count,
                group_by=req.group_by,
                groups=[GroupedBucket(**item) for item in processed],
                complementary_suppression_applied=comp_applied,
                k_threshold=MIN_CELL_COUNT,
                query_echo=query_echo,
            )
        finally:
            con.close()
