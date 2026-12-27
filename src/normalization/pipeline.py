"""Phase 4 normalization pipeline (private staging -> private normalized DuckDB).

Reads output/private/staging.duckdb (read-only) and writes atomically to
output/private/normalized.duckdb. Preserves staging.duckdb unchanged, performs NO
pseudonymization (Phase 5), and emits a PII-free aggregate data quality report
to output/reports/data_quality_report.json.
"""

from __future__ import annotations

import json
import os
import time
import uuid
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import duckdb

from src.config import DEFAULT_OUTPUT_DIR, HBA1C_LOINC_CODE
from src.logging_setup import get_logger
from src.normalization.drugs import contains_ingredient, normalize_drug_name
from src.normalization.units import (
    IFCC_TO_NGSP_INTERCEPT,
    IFCC_TO_NGSP_SLOPE,
)


@dataclass(frozen=True)
class NormalizationSummary:
    run_id: str
    staging_run_id: str
    run_timestamp_utc: str
    elapsed_seconds: float
    normalized_db_path: str
    report_path: str
    tables_reconciled: bool
    counts: dict[str, dict[str, int]]

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _sql_literal(value: str) -> str:
    return "'" + value.replace("'", "''") + "'"


def _build_drug_mapping_rows(con: duckdb.DuckDBPyConnection) -> list[tuple[str, str, str, str]]:
    """Build deterministic mapping for every distinct raw medication description."""
    rows = con.execute(
        "SELECT DISTINCT DESCRIPTION FROM stg.staged_medications ORDER BY DESCRIPTION"
    ).fetchall()
    out: list[tuple[str, str, str, str]] = []
    for (raw_desc,) in rows:
        raw_s = raw_desc or ""
        nd = normalize_drug_name(raw_s)
        out.append((raw_s, nd.description_canonical, nd.generic_name, nd.mapping_source))
    return out


def _build_obs_canonical_name_rows(con: duckdb.DuckDBPyConnection) -> list[tuple[str, str]]:
    """Pick one deterministic canonical description per observation CODE.

    Rule: most frequent trimmed description (tie-broken alphabetically) so labels are
    stable across repeated runs while preserving description_raw on every row.
    """
    rows = con.execute(
        """
        WITH counts AS (
            SELECT
                trim(CODE) AS code,
                trim(regexp_replace(DESCRIPTION, '\\s+', ' ', 'g')) AS desc_clean,
                count(*) AS cnt
            FROM stg.staged_observations
            GROUP BY 1, 2
        ),
        ranked AS (
            SELECT
                code,
                desc_clean,
                row_number() OVER (PARTITION BY code ORDER BY cnt DESC, desc_clean ASC) AS rn
            FROM counts
        )
        SELECT code, desc_clean FROM ranked WHERE rn = 1 ORDER BY code
        """
    ).fetchall()
    return [(str(c), str(d)) for c, d in rows]


def run_normalization(
    output_dir: Path = DEFAULT_OUTPUT_DIR,
) -> NormalizationSummary:
    """Normalize staged records from staging.duckdb into private normalized.duckdb."""
    t0 = time.perf_counter()
    output_dir = Path(output_dir).resolve()
    private_dir = output_dir / "private"
    reports_dir = output_dir / "reports"
    logs_dir = output_dir / "logs"
    private_dir.mkdir(parents=True, exist_ok=True)
    reports_dir.mkdir(parents=True, exist_ok=True)
    logs_dir.mkdir(parents=True, exist_ok=True)

    staging_db = private_dir / "staging.duckdb"
    if not staging_db.exists():
        raise FileNotFoundError(
            f"Staging database not found: {staging_db}. Run Phase 3 `ingest` first."
        )

    final_db = private_dir / "normalized.duckdb"
    tmp_db = private_dir / "normalized.duckdb.tmp"
    if tmp_db.exists():
        tmp_db.unlink()

    run_id = f"norm_{uuid.uuid4().hex[:12]}"
    run_ts = datetime.now(timezone.utc).isoformat()
    logger = get_logger("cdp.normalization", log_file=logs_dir / "pipeline.jsonl")
    logger.info("Starting Phase 4 normalization", extra={"run_id": run_id})

    con: duckdb.DuckDBPyConnection | None = None
    try:
        con = duckdb.connect(str(tmp_db))
        con.execute("PRAGMA threads=4")
        # Attach staging database READ-ONLY so Phase 3 outputs can never be mutated
        con.execute(f"ATTACH {_sql_literal(staging_db.as_posix())} AS stg (READ_ONLY)")

        staging_run_row = con.execute(
            "SELECT run_id, reference_date FROM stg.ingestion_runs LIMIT 1"
        ).fetchone()
        staging_run_id = str(staging_run_row[0])
        ref_date = staging_run_row[1]

        con.execute(
            """
            CREATE TABLE normalization_runs (
                run_id            VARCHAR PRIMARY KEY,
                staging_run_id    VARCHAR NOT NULL,
                run_timestamp_utc VARCHAR NOT NULL,
                reference_date    DATE NOT NULL
            )
            """
        )
        con.execute(
            "INSERT INTO normalization_runs VALUES (?, ?, ?, ?)",
            [run_id, staging_run_id, run_ts, ref_date],
        )
        con.execute(
            """
            CREATE TABLE normalization_rejected_rows (
                run_id            VARCHAR NOT NULL,
                table_name        VARCHAR NOT NULL,
                source_row_number BIGINT NOT NULL,
                rule_id           VARCHAR NOT NULL,
                reason_code       VARCHAR NOT NULL,
                detail_safe       VARCHAR NOT NULL
            )
            """
        )

        # ------------------------------------------------------------------
        # 1. PATIENTS (normalize dates/case/whitespace; preserve raw values)
        # ------------------------------------------------------------------
        con.execute(
            """
            CREATE TABLE norm_patients AS
            SELECT
                source_row_number,
                trim("Id") AS patient_raw_id,
                "BIRTHDATE" AS birth_date_raw,
                try_cast(substr(trim("BIRTHDATE"), 1, 10) AS DATE) AS birth_date,
                nullif(trim("DEATHDATE"), '') AS death_date_raw,
                CASE WHEN trim("DEATHDATE") = '' THEN NULL
                     ELSE try_cast(substr(trim("DEATHDATE"), 1, 10) AS DATE)
                END AS death_date,
                nullif(trim("MARITAL"), '') AS marital_raw,
                nullif(upper(trim("MARITAL")), '') AS marital,
                lower(trim("RACE")) AS race,
                lower(trim("ETHNICITY")) AS ethnicity,
                upper(trim("GENDER")) AS gender,
                trim("STATE") AS state,
                nullif(trim("COUNTY"), '') AS county,
                nullif(trim("CITY"), '') AS city,
                nullif(trim("ZIP"), '') AS zip,
                try_cast(trim("HEALTHCARE_EXPENSES") AS DOUBLE) AS healthcare_expenses,
                try_cast(trim("HEALTHCARE_COVERAGE") AS DOUBLE) AS healthcare_coverage,
                -- Preserve direct PII columns ONLY in private layer for Phase 5 leak-scanning & drop
                "SSN", "DRIVERS", "PASSPORT", "PREFIX", "FIRST", "LAST",
                "SUFFIX", "MAIDEN", "BIRTHPLACE", "ADDRESS", "LAT", "LON"
            FROM stg.staged_patients
            ORDER BY source_row_number
            """
        )

        # ------------------------------------------------------------------
        # 2. CONDITIONS (literal calendar dates + post-death flag)
        # ------------------------------------------------------------------
        con.execute(
            """
            CREATE TABLE norm_conditions AS
            SELECT
                c.source_row_number,
                trim(c."PATIENT") AS patient_raw_id,
                nullif(trim(c."ENCOUNTER"), '') AS encounter_raw_id,
                c."START" AS start_raw,
                try_cast(substr(trim(c."START"), 1, 10) AS DATE) AS start_date,
                nullif(trim(c."STOP"), '') AS stop_raw,
                CASE WHEN trim(c."STOP") = '' THEN NULL
                     ELSE try_cast(substr(trim(c."STOP"), 1, 10) AS DATE)
                END AS stop_date,
                trim(c."CODE") AS code,
                trim(c."DESCRIPTION") AS description_raw,
                trim(regexp_replace(c."DESCRIPTION", '\\s+', ' ', 'g')) AS description,
                CASE
                    WHEN p.death_date IS NULL THEN 'NONE'
                    WHEN try_cast(substr(trim(c."START"), 1, 10) AS DATE) <= p.death_date THEN 'NONE'
                    WHEN try_cast(substr(trim(c."START"), 1, 10) AS DATE) = p.death_date + INTERVAL 1 DAY
                        THEN 'POST_DEATH_TIMEZONE_BOUNDARY'
                    ELSE 'POST_DEATH_CLINICAL'
                END AS data_quality_flag
            FROM stg.staged_conditions c
            JOIN norm_patients p ON trim(c."PATIENT") = p.patient_raw_id
            ORDER BY c.source_row_number
            """
        )

        # ------------------------------------------------------------------
        # 3. MEDICATIONS (calendar dates + full UTC timestamps + generic drugs + post-death flag)
        # ------------------------------------------------------------------
        drug_map_rows = _build_drug_mapping_rows(con)
        con.execute(
            """
            CREATE TEMP TABLE _drug_map (
                description_raw       VARCHAR PRIMARY KEY,
                description_canonical VARCHAR NOT NULL,
                generic_name          VARCHAR NOT NULL,
                mapping_source        VARCHAR NOT NULL
            )
            """
        )
        con.executemany("INSERT INTO _drug_map VALUES (?, ?, ?, ?)", drug_map_rows)

        con.execute(
            """
            CREATE TABLE norm_medications AS
            SELECT
                m.source_row_number,
                trim(m."PATIENT") AS patient_raw_id,
                nullif(trim(m."ENCOUNTER"), '') AS encounter_raw_id,
                nullif(trim(m."PAYER"), '') AS payer_raw_id,
                m."START" AS start_raw,
                try_cast(substr(trim(m."START"), 1, 10) AS DATE) AS start_date,
                CASE WHEN trim(m."START") LIKE '%T%Z'
                     THEN try_cast(trim(m."START") AS TIMESTAMPTZ)
                     ELSE NULL
                END AS start_ts_utc,
                nullif(trim(m."STOP"), '') AS stop_raw,
                CASE WHEN trim(m."STOP") = '' THEN NULL
                     ELSE try_cast(substr(trim(m."STOP"), 1, 10) AS DATE)
                END AS stop_date,
                CASE WHEN trim(m."STOP") LIKE '%T%Z'
                     THEN try_cast(trim(m."STOP") AS TIMESTAMPTZ)
                     ELSE NULL
                END AS stop_ts_utc,
                trim(m."CODE") AS code,
                m."DESCRIPTION" AS description_raw,
                dm.description_canonical,
                dm.generic_name,
                dm.mapping_source AS drug_mapping_source,
                try_cast(trim(m."BASE_COST") AS DOUBLE) AS base_cost,
                try_cast(trim(m."PAYER_COVERAGE") AS DOUBLE) AS payer_coverage,
                try_cast(trim(m."DISPENSES") AS INTEGER) AS dispenses,
                try_cast(trim(m."TOTALCOST") AS DOUBLE) AS total_cost,
                nullif(trim(m."REASONCODE"), '') AS reason_code,
                nullif(trim(regexp_replace(m."REASONDESCRIPTION", '\\s+', ' ', 'g')), '') AS reason_description,
                CASE
                    WHEN p.death_date IS NULL THEN 'NONE'
                    WHEN try_cast(substr(trim(m."START"), 1, 10) AS DATE) <= p.death_date THEN 'NONE'
                    WHEN try_cast(substr(trim(m."START"), 1, 10) AS DATE) = p.death_date + INTERVAL 1 DAY
                        THEN 'POST_DEATH_TIMEZONE_BOUNDARY'
                    ELSE 'POST_DEATH_CLINICAL'
                END AS data_quality_flag
            FROM stg.staged_medications m
            JOIN norm_patients p ON trim(m."PATIENT") = p.patient_raw_id
            JOIN _drug_map dm ON m."DESCRIPTION" = dm.description_raw
            ORDER BY m.source_row_number
            """
        )

        # ------------------------------------------------------------------
        # 4. OBSERVATIONS (dates + timestamps + unit normalization + Globulin flag + 'null' -> NULL)
        # ------------------------------------------------------------------
        canon_rows = _build_obs_canonical_name_rows(con)
        con.execute(
            """
            CREATE TEMP TABLE _obs_canon (
                code           VARCHAR PRIMARY KEY,
                canonical_name VARCHAR NOT NULL
            )
            """
        )
        con.executemany("INSERT INTO _obs_canon VALUES (?, ?)", canon_rows)

        con.execute(
            f"""
            CREATE TEMP TABLE _obs_eval AS
            SELECT
                o.source_row_number,
                trim(o."PATIENT") AS patient_raw_id,
                nullif(trim(o."ENCOUNTER"), '') AS encounter_raw_id,
                o."DATE" AS obs_raw,
                try_cast(substr(trim(o."DATE"), 1, 10) AS DATE) AS obs_date,
                CASE WHEN trim(o."DATE") LIKE '%T%Z'
                     THEN try_cast(trim(o."DATE") AS TIMESTAMPTZ)
                     ELSE NULL
                END AS obs_ts_utc,
                trim(o."CODE") AS code,
                trim(o."DESCRIPTION") AS description_raw,
                oc.canonical_name,
                o."VALUE" AS value_raw,
                trim(o."VALUE") AS value_text,
                lower(trim(o."TYPE")) AS obs_type,
                CASE WHEN lower(trim(o."UNITS")) = 'null' OR trim(o."UNITS") = ''
                     THEN NULL
                     ELSE trim(o."UNITS")
                END AS unit_raw,
                trim(o."UNITS") AS _u_trim,
                lower(trim(o."UNITS")) AS _u_low,
                CASE WHEN lower(trim(o."TYPE")) = 'numeric'
                     THEN try_cast(trim(o."VALUE") AS DOUBLE)
                     ELSE NULL
                END AS _v_num,
                p.death_date AS _death_date
            FROM stg.staged_observations o
            JOIN norm_patients p ON trim(o."PATIENT") = p.patient_raw_id
            JOIN _obs_canon oc ON trim(o."CODE") = oc.code
            """
        )

        con.execute(
            f"""
            CREATE TEMP TABLE _obs_classified AS
            SELECT
                source_row_number,
                patient_raw_id,
                encounter_raw_id,
                obs_raw,
                obs_date,
                obs_ts_utc,
                code,
                description_raw,
                canonical_name,
                value_raw,
                value_text,
                obs_type,
                unit_raw,
                -- Normalized numeric value (only scale for scientifically established HbA1c IFCC -> NGSP)
                CASE
                    WHEN code = '{HBA1C_LOINC_CODE}' AND _u_low = 'mmol/mol' AND _v_num IS NOT NULL
                        THEN round({IFCC_TO_NGSP_SLOPE} * _v_num + {IFCC_TO_NGSP_INTERCEPT}, 6)
                    ELSE _v_num
                END AS value_numeric,
                -- Normalized unit
                CASE
                    WHEN _u_low = 'null' OR _u_trim = '' THEN NULL
                    WHEN code = '{HBA1C_LOINC_CODE}' AND _u_trim = '%' THEN '%'
                    WHEN code = '{HBA1C_LOINC_CODE}' AND _u_low = 'mmol/mol' THEN '%'
                    WHEN code = '{HBA1C_LOINC_CODE}' THEN NULL
                    WHEN code IN ('1742-6', '1920-8', '6768-6') AND _u_trim = '[iU]/L' THEN 'U/L'
                    WHEN code = '33914-3' AND _u_trim = 'mL/min' THEN 'mL/min/{{1.73_m2}}'
                    ELSE _u_trim
                END AS unit_normalized,
                -- Unit normalization status
                CASE
                    WHEN _u_low = 'null' THEN 'MISSING_SENTINEL_NULL'
                    WHEN code = '{HBA1C_LOINC_CODE}' AND _u_trim = '%' THEN 'CANONICAL'
                    WHEN code = '{HBA1C_LOINC_CODE}' AND _u_low = 'mmol/mol' THEN 'CONVERTED_IFCC_TO_NGSP'
                    WHEN code = '{HBA1C_LOINC_CODE}' THEN 'UNEXPECTED_UNIT'
                    WHEN _u_trim = '' AND obs_type = 'text' THEN 'NOT_APPLICABLE_TEXT'
                    WHEN _u_trim = '' AND obs_type = 'numeric' THEN 'MISSING_UNIT_NUMERIC'
                    WHEN code = '10834-0' AND _u_trim = 'g/L' THEN 'FLAGGED_SUSPECTED_MISLABEL'
                    WHEN code IN ('1742-6', '1920-8', '6768-6') AND _u_trim = '[iU]/L' THEN 'SYNONYM_MAPPED'
                    WHEN code = '33914-3' AND _u_trim = 'mL/min' THEN 'SYNONYM_MAPPED'
                    ELSE 'CANONICAL'
                END AS unit_status,
                -- Data quality flag (preserves post-death rows and Globulin anomalies!)
                CASE
                    WHEN code = '10834-0' AND _u_trim = 'g/L' THEN 'POTENTIAL_MISLABELED_UNIT'
                    WHEN _death_date IS NOT NULL AND obs_date > _death_date THEN
                        CASE
                            WHEN code IN ('69453-9', 'DALY', 'QALY', 'QOLS') THEN 'POST_DEATH_EXPECTED'
                            WHEN obs_date = _death_date + INTERVAL 1 DAY THEN 'POST_DEATH_TIMEZONE_BOUNDARY'
                            ELSE 'POST_DEATH_CLINICAL'
                        END
                    WHEN _u_trim = '' AND obs_type = 'numeric' THEN 'MISSING_UNIT_NUMERIC'
                    ELSE 'NONE'
                END AS data_quality_flag,
                -- Rejection check for incompatible HbA1c units
                (code = '{HBA1C_LOINC_CODE}' AND _u_trim <> '%' AND _u_low <> 'mmol/mol') AS _reject_unit,
                _u_trim
            FROM _obs_eval
            """
        )

        # Record any rejected HbA1c unexpected-unit rows
        con.execute(
            f"""
            INSERT INTO normalization_rejected_rows
            SELECT
                {_sql_literal(run_id)} AS run_id,
                'observations' AS table_name,
                source_row_number,
                'UNIT-06' AS rule_id,
                'UNEXPECTED_LAB_UNIT' AS reason_code,
                'code={HBA1C_LOINC_CODE},unexpected_unit=' || coalesce(nullif(_u_trim, ''), 'EMPTY') AS detail_safe
            FROM _obs_classified
            WHERE _reject_unit
            ORDER BY source_row_number
            """
        )

        con.execute(
            """
            CREATE TABLE norm_observations AS
            SELECT
                source_row_number,
                patient_raw_id,
                encounter_raw_id,
                obs_raw,
                obs_date,
                obs_ts_utc,
                code,
                description_raw,
                canonical_name,
                value_raw,
                value_text,
                value_numeric,
                obs_type,
                unit_raw,
                unit_normalized,
                unit_status,
                data_quality_flag
            FROM _obs_classified
            WHERE NOT _reject_unit
            ORDER BY source_row_number
            """
        )

        con.execute("DROP TABLE IF EXISTS _obs_eval")
        con.execute("DROP TABLE IF EXISTS _obs_classified")
        con.execute("DROP TABLE IF EXISTS _drug_map")
        con.execute("DROP TABLE IF EXISTS _obs_canon")

        # ------------------------------------------------------------------
        # 5. Build comprehensive PII-free Data Quality Report (from actual data!)
        # ------------------------------------------------------------------
        counts: dict[str, dict[str, int]] = {}
        for tbl in ("patients", "conditions", "medications", "observations"):
            in_cnt = int(con.execute(f"SELECT count(*) FROM stg.staged_{tbl}").fetchone()[0])
            out_cnt = int(con.execute(f"SELECT count(*) FROM norm_{tbl}").fetchone()[0])
            rej_cnt = int(
                con.execute(
                    "SELECT count(*) FROM normalization_rejected_rows WHERE table_name = ?",
                    [tbl],
                ).fetchone()[0]
            )
            counts[tbl] = {
                "staged_input_rows": in_cnt,
                "normalized_output_rows": out_cnt,
                "normalization_rejected_rows": rej_cnt,
                "reconciled": int(in_cnt == out_cnt + rej_cnt),
            }
        all_reconciled = all(v["reconciled"] == 1 for v in counts.values())
        if not all_reconciled:
            raise RuntimeError(f"Normalization reconciliation failed: {counts}")

        # Phase 3 ingestion audit counts (read-only from staging)
        ing_rejects = con.execute(
            """
            SELECT table_name, reason_code, count(*)::BIGINT
            FROM stg.audit_rejected_rows
            GROUP BY 1, 2 ORDER BY 1, 2
            """
        ).fetchall()
        norm_rejects = con.execute(
            """
            SELECT table_name, reason_code, count(*)::BIGINT
            FROM normalization_rejected_rows
            GROUP BY 1, 2 ORDER BY 1, 2
            """
        ).fetchall()

        # Drug normalization statistics
        drug_sources = {
            str(r[0]): int(r[1])
            for r in con.execute(
                "SELECT drug_mapping_source, count(*)::BIGINT FROM norm_medications GROUP BY 1 ORDER BY 1"
            ).fetchall()
        }
        distinct_raw_descs = int(
            con.execute("SELECT count(DISTINCT description_raw) FROM norm_medications").fetchone()[0]
        )
        distinct_canon_descs = int(
            con.execute("SELECT count(DISTINCT description_canonical) FROM norm_medications").fetchone()[0]
        )
        distinct_generics = int(
            con.execute("SELECT count(DISTINCT generic_name) FROM norm_medications").fetchone()[0]
        )
        # Count distinct generics that contain exact ingredient 'metformin'
        all_generic_names = [
            r[0] for r in con.execute("SELECT DISTINCT generic_name FROM norm_medications ORDER BY 1").fetchall()
        ]
        metformin_generics = [g for g in all_generic_names if contains_ingredient(g, "metformin")]
        metformin_rows = 0
        if metformin_generics:
            placeholders = ", ".join("?" for _ in metformin_generics)
            metformin_rows = int(
                con.execute(
                    f"SELECT count(*) FROM norm_medications WHERE generic_name IN ({placeholders})",
                    metformin_generics,
                ).fetchone()[0]
            )

        # Observation unit status & HbA1c / Globulin statistics
        unit_status_counts = {
            str(r[0]): int(r[1])
            for r in con.execute(
                "SELECT unit_status, count(*)::BIGINT FROM norm_observations GROUP BY 1 ORDER BY 1"
            ).fetchall()
        }
        glob_stats = con.execute(
            """
            SELECT
                unit_raw,
                unit_normalized,
                unit_status,
                count(*)::BIGINT AS rows,
                round(min(value_numeric), 3) AS min_val,
                round(median(value_numeric), 3) AS median_val,
                round(max(value_numeric), 3) AS max_val
            FROM norm_observations
            WHERE code = '10834-0'
            GROUP BY 1, 2, 3
            ORDER BY 1
            """
        ).fetchall()
        hba1c_stats_row = con.execute(
            f"""
            SELECT
                count(*)::BIGINT,
                count(DISTINCT patient_raw_id)::BIGINT,
                sum(CASE WHEN unit_status = 'CANONICAL' THEN 1 ELSE 0 END)::BIGINT,
                sum(CASE WHEN unit_status = 'CONVERTED_IFCC_TO_NGSP' THEN 1 ELSE 0 END)::BIGINT,
                round(min(value_numeric), 3),
                round(median(value_numeric), 3),
                round(max(value_numeric), 3),
                sum(CASE WHEN value_numeric = 5.7 THEN 1 ELSE 0 END)::BIGINT,
                sum(CASE WHEN value_numeric > 5.7 THEN 1 ELSE 0 END)::BIGINT
            FROM norm_observations
            WHERE code = '{HBA1C_LOINC_CODE}'
            """
        ).fetchone()

        # Post-death flags across child tables
        post_death_summary = {}
        for tbl in ("conditions", "medications", "observations"):
            rows_pd = con.execute(
                f"SELECT data_quality_flag, count(*)::BIGINT FROM norm_{tbl} WHERE data_quality_flag <> 'NONE' GROUP BY 1 ORDER BY 1"
            ).fetchall()
            post_death_summary[tbl] = {str(r[0]): int(r[1]) for r in rows_pd}

        # Missing value counts (after literal 'null' -> NULL conversion)
        missing_summary = {
            "patients": {
                "death_date_null": int(con.execute("SELECT count(*) FROM norm_patients WHERE death_date IS NULL").fetchone()[0]),
                "marital_null": int(con.execute("SELECT count(*) FROM norm_patients WHERE marital IS NULL").fetchone()[0]),
                "zip_null": int(con.execute("SELECT count(*) FROM norm_patients WHERE zip IS NULL").fetchone()[0]),
            },
            "conditions": {
                "stop_date_null": int(con.execute("SELECT count(*) FROM norm_conditions WHERE stop_date IS NULL").fetchone()[0]),
            },
            "medications": {
                "stop_date_null": int(con.execute("SELECT count(*) FROM norm_medications WHERE stop_date IS NULL").fetchone()[0]),
                "reason_code_null": int(con.execute("SELECT count(*) FROM norm_medications WHERE reason_code IS NULL").fetchone()[0]),
                "reason_description_null": int(con.execute("SELECT count(*) FROM norm_medications WHERE reason_description IS NULL").fetchone()[0]),
            },
            "observations": {
                "encounter_raw_id_null": int(con.execute("SELECT count(*) FROM norm_observations WHERE encounter_raw_id IS NULL").fetchone()[0]),
                "unit_raw_null_incl_sentinel": int(con.execute("SELECT count(*) FROM norm_observations WHERE unit_raw IS NULL").fetchone()[0]),
                "literal_null_sentinel_converted": unit_status_counts.get("MISSING_SENTINEL_NULL", 0),
                "value_numeric_null_text_obs": int(con.execute("SELECT count(*) FROM norm_observations WHERE value_numeric IS NULL").fetchone()[0]),
            },
        }

        # Non-exact medication overlap (preserved per Decision 5)
        non_exact_med_overlap = int(
            con.execute(
                """
                SELECT count(*) - count(DISTINCT (patient_raw_id, code, start_raw, coalesce(stop_raw, '')))
                FROM norm_medications
                """
            ).fetchone()[0]
        )

        # Multi-description observation codes note (incl. 5767-9 Appearance/Odor of Urine)
        multi_desc_codes = int(
            con.execute(
                """
                SELECT count(*) FROM (
                    SELECT code FROM norm_observations GROUP BY code HAVING count(DISTINCT description_raw) > 1
                )
                """
            ).fetchone()[0]
        )

        elapsed = round(time.perf_counter() - t0, 3)

        report: dict[str, Any] = {
            "run_id": run_id,
            "staging_run_id": staging_run_id,
            "run_timestamp_utc": run_ts,
            "elapsed_seconds": elapsed,
            "reference_date": str(ref_date),
            "all_tables_reconciled": all_reconciled,
            "table_counts": counts,
            "date_normalization": {
                "policy": "literal YYYY-MM-DD calendar dates preserved without timezone conversion; full UTC timestamps retained in private layer",
                "patients_birth_date_normalized": counts["patients"]["normalized_output_rows"],
                "patients_death_date_normalized": int(
                    con.execute("SELECT count(*) FROM norm_patients WHERE death_date IS NOT NULL").fetchone()[0]
                ),
                "conditions_start_date_normalized": counts["conditions"]["normalized_output_rows"],
                "conditions_stop_date_normalized": int(
                    con.execute("SELECT count(*) FROM norm_conditions WHERE stop_date IS NOT NULL").fetchone()[0]
                ),
                "medications_start_timestamps_preserved": int(
                    con.execute("SELECT count(*) FROM norm_medications WHERE start_ts_utc IS NOT NULL").fetchone()[0]
                ),
                "medications_stop_timestamps_preserved": int(
                    con.execute("SELECT count(*) FROM norm_medications WHERE stop_ts_utc IS NOT NULL").fetchone()[0]
                ),
                "observations_timestamps_preserved": int(
                    con.execute("SELECT count(*) FROM norm_observations WHERE obs_ts_utc IS NOT NULL").fetchone()[0]
                ),
            },
            "missing_values": missing_summary,
            "drug_normalization": {
                "distinct_raw_descriptions": distinct_raw_descs,
                "distinct_canonical_descriptions": distinct_canon_descs,
                "distinct_generic_names": distinct_generics,
                "rows_by_mapping_source": drug_sources,
                "metformin_generic_names_matched": metformin_generics,
                "metformin_rows_matched": metformin_rows,
            },
            "laboratory_normalization": {
                "unit_status_counts": unit_status_counts,
                "multi_description_codes_standardized": multi_desc_codes,
                "globulin_10834_0_anomaly": {
                    "note": (
                        "Preserved raw values and units untouched without multiplying/dividing by 10. "
                        "Rows labeled 'g/L' show values ~2.0-3.5 (matching g/dL physiological scale) "
                        "and are flagged POTENTIAL_MISLABELED_UNIT."
                    ),
                    "breakdown": [
                        {
                            "unit_raw": r[0],
                            "unit_normalized": r[1],
                            "unit_status": r[2],
                            "rows": int(r[3]),
                            "min": float(r[4]) if r[4] is not None else None,
                            "median": float(r[5]) if r[5] is not None else None,
                            "max": float(r[6]) if r[6] is not None else None,
                        }
                        for r in glob_stats
                    ],
                },
                "hba1c_4548_4": {
                    "total_rows": int(hba1c_stats_row[0] or 0),
                    "distinct_patients": int(hba1c_stats_row[1] or 0),
                    "canonical_percent_rows": int(hba1c_stats_row[2] or 0),
                    "converted_ifcc_mmol_mol_rows": int(hba1c_stats_row[3] or 0),
                    "min_percent": float(hba1c_stats_row[4]) if hba1c_stats_row[4] is not None else None,
                    "median_percent": float(hba1c_stats_row[5]) if hba1c_stats_row[5] is not None else None,
                    "max_percent": float(hba1c_stats_row[6]) if hba1c_stats_row[6] is not None else None,
                    "rows_equal_5_7": int(hba1c_stats_row[7] or 0),
                    "rows_strictly_gt_5_7": int(hba1c_stats_row[8] or 0),
                },
            },
            "data_quality_flags_by_table": post_death_summary,
            "duplicates_summary": {
                "phase3_ingestion_audit_counts": [
                    {"table": str(t), "reason_code": str(r), "rows": int(c)} for t, r, c in ing_rejects
                ],
                "phase4_normalization_rejections": [
                    {"table": str(t), "reason_code": str(r), "rows": int(c)} for t, r, c in norm_rejects
                ],
                "preserved_non_exact_medication_key_overlaps": non_exact_med_overlap,
            },
            "uncertainties_and_limitations": [
                "Globulin (LOINC 10834-0): 12,773 rows labeled g/L have values matching g/dL scale; preserved without scaling pending source-system verification.",
                "LOINC 5767-9 appears under two distinct concepts ('Appearance of Urine' and 'Odor of Urine'); description_raw is preserved in private layer.",
                "Post-death medication START rows (+1 day after DEATHDATE) likely reflect UTC vs local timezone boundaries; retained and flagged POST_DEATH_TIMEZONE_BOUNDARY.",
                "Brand-only drug packs/devices use an explicit verified lookup table (VERIFIED_BRAND_TO_GENERIC); unseen brand-only products in other datasets are retained transparently.",
                "Synthea source typo 'hydrocholoride' (RxNorm 834357) is explicitly handled in salt modifier stripping.",
            ],
        }

        con.execute(
            """
            CREATE TABLE normalization_rule_impact (
                run_id        VARCHAR NOT NULL,
                category      VARCHAR NOT NULL,
                rule_name     VARCHAR NOT NULL,
                affected_rows BIGINT NOT NULL
            )
            """
        )
        impact_rows = [
            (run_id, "MISSING", "literal_null_sentinel_to_NULL", missing_summary["observations"]["literal_null_sentinel_converted"]),
            (run_id, "UNIT", "synonym_mapped_units", unit_status_counts.get("SYNONYM_MAPPED", 0)),
            (run_id, "UNIT", "hba1c_ifcc_converted_to_percent", unit_status_counts.get("CONVERTED_IFCC_TO_NGSP", 0)),
            (run_id, "UNIT_FLAG", "globulin_10834_0_suspected_mislabel", unit_status_counts.get("FLAGGED_SUSPECTED_MISLABEL", 0)),
            (run_id, "UNIT_REJECT", "unexpected_hba1c_unit_rejected", counts["observations"]["normalization_rejected_rows"]),
            (run_id, "DRUG", "medications_generic_normalized", counts["medications"]["normalized_output_rows"]),
            (run_id, "FLAG", "medications_post_death_tz_boundary", post_death_summary["medications"].get("POST_DEATH_TIMEZONE_BOUNDARY", 0)),
            (run_id, "FLAG", "observations_post_death_expected", post_death_summary["observations"].get("POST_DEATH_EXPECTED", 0)),
            (run_id, "FLAG", "observations_post_death_clinical", post_death_summary["observations"].get("POST_DEATH_CLINICAL", 0)),
        ]
        con.executemany("INSERT INTO normalization_rule_impact VALUES (?, ?, ?, ?)", impact_rows)

        con.execute("DETACH stg")
        con.execute("CHECKPOINT")
        con.close()
        con = None

        os.replace(tmp_db, final_db)
    except Exception:
        if con is not None:
            con.close()
        if tmp_db.exists():
            tmp_db.unlink()
        raise

    report_path = reports_dir / "data_quality_report.json"
    report_path.write_text(json.dumps(report, indent=2), encoding="utf-8")

    summary = NormalizationSummary(
        run_id=run_id,
        staging_run_id=staging_run_id,
        run_timestamp_utc=run_ts,
        elapsed_seconds=elapsed,
        normalized_db_path=str(final_db),
        report_path=str(report_path),
        tables_reconciled=all_reconciled,
        counts=counts,
    )
    logger.info(
        "Phase 4 normalization completed",
        extra={
            "run_id": run_id,
            "elapsed_seconds": elapsed,
            "all_tables_reconciled": all_reconciled,
            "report_path": str(report_path),
        },
    )
    return summary
