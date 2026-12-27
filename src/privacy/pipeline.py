"""Phase 5 privacy, pseudonymization & de-identification pipeline.

Reads:
  - output/private/normalized.duckdb (read-only)
  - output/private/staging.duckdb (read-only, for ingestion audit ledger)

Writes atomically:
  - output/research/clinical_research.duckdb  (ZERO direct PII, ZERO exact birth/death
    dates, ZERO city/zip/county/birthplace/lat/lon, ZERO exact cost floats)
  - output/private/private_audit.duckdb       (admin-only: rejected_rows with row_hmac,
    private_patient_dates, private_raw_event_meta)
  - output/reports/privacy_report.json        (PII-free summary + automated leak scan)
"""

from __future__ import annotations

import json
import os
import time
import uuid
from dataclasses import asdict, dataclass
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

import duckdb
import pandas as pd

from src.config import DEFAULT_OUTPUT_DIR, DEFAULT_SECRET_KEY_PATH, MIN_ADULT_AGE_YEARS
from src.logging_setup import get_logger
from src.privacy.deidentify import (
    DROPPED_MEDICATION_COLUMNS,
    DROPPED_PATIENT_COLUMNS,
    age_band,
    coverage_band,
    exact_age_years,
    expense_band,
    group_race,
)
from src.privacy.leak_scanner import run_leak_scan
from src.privacy.pseudonymizer import (
    PrivacyError,
    Pseudonymizer,
    assert_no_collisions,
    load_or_create_hmac_key,
)

SCHEMA_VERSION = "1.0.0"


@dataclass(frozen=True)
class DeidentificationSummary:
    run_id: str
    normalization_run_id: str
    run_timestamp_utc: str
    reference_date: str
    date_shifted: bool
    key_source: str
    elapsed_seconds: float
    research_db_path: str
    private_audit_db_path: str
    privacy_report_path: str
    leak_scan_passed: bool
    counts: dict[str, int]

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _sql_lit(value: str) -> str:
    return "'" + value.replace("'", "''") + "'"


def _build_rare_cell_summary(res_con: duckdb.DuckDBPyConnection) -> dict[str, Any]:
    """Compute aggregate rare-cell posture (< 10 patients) without revealing raw IDs."""
    rare_dx = int(
        res_con.execute(
            """
            SELECT count(*) FROM (
                SELECT code, count(DISTINCT patient_id) AS n
                FROM conditions GROUP BY code HAVING n < 10
            )
            """
        ).fetchone()[0]
    )
    total_dx = int(res_con.execute("SELECT count(DISTINCT code) FROM conditions").fetchone()[0])

    rare_med = int(
        res_con.execute(
            """
            SELECT count(*) FROM (
                SELECT code, count(DISTINCT patient_id) AS n
                FROM medications GROUP BY code HAVING n < 10
            )
            """
        ).fetchone()[0]
    )
    total_med = int(res_con.execute("SELECT count(DISTINCT code) FROM medications").fetchone()[0])

    race_counts = {
        str(r[0]): int(r[1])
        for r in res_con.execute(
            "SELECT race_group, count(*)::BIGINT FROM patients GROUP BY 1 ORDER BY 1"
        ).fetchall()
    }
    return {
        "k_threshold": 10,
        "distinct_condition_codes": total_dx,
        "rare_condition_codes_lt_10": rare_dx,
        "distinct_medication_codes": total_med,
        "rare_medication_codes_lt_10": rare_med,
        "race_group_patient_counts": race_counts,
        "note": "Rare diagnosis/medication codes (<10 patients) are hidden from API catalog options and suppressed on query.",
    }


def run_deidentification(
    *,
    output_dir: Path = DEFAULT_OUTPUT_DIR,
    key_path: Path = DEFAULT_SECRET_KEY_PATH,
    date_shift: bool = False,
) -> DeidentificationSummary:
    """Execute Phase 5 pseudonymization, de-identification, audit separation, and leak scan."""
    t0 = time.perf_counter()
    output_dir = Path(output_dir).resolve()
    private_dir = output_dir / "private"
    research_dir = output_dir / "research"
    reports_dir = output_dir / "reports"
    logs_dir = output_dir / "logs"

    normalized_db_path = private_dir / "normalized.duckdb"
    staging_db_path = private_dir / "staging.duckdb"
    if not normalized_db_path.exists():
        raise PrivacyError(
            f"Normalized database not found at {normalized_db_path}. Run 'normalize' first."
        )

    research_dir.mkdir(parents=True, exist_ok=True)
    private_dir.mkdir(parents=True, exist_ok=True)
    reports_dir.mkdir(parents=True, exist_ok=True)
    logs_dir.mkdir(parents=True, exist_ok=True)

    logger = get_logger("cdp.privacy", log_file=logs_dir / "pipeline.jsonl")
    key_bytes, key_source = load_or_create_hmac_key(key_path=key_path)
    pseudo = Pseudonymizer(key_bytes)
    logger.info(
        "phase5_key_ready",
        extra={"key_source": key_source, "date_shift": date_shift},
    )

    run_id = f"priv_{uuid.uuid4().hex[:12]}"
    run_ts = datetime.now(timezone.utc).isoformat()

    research_db_path = research_dir / "clinical_research.duckdb"
    private_audit_db_path = private_dir / "private_audit.duckdb"
    research_tmp_path = research_dir / f".clinical_research.{run_id}.tmp.duckdb"
    audit_tmp_path = private_dir / f".private_audit.{run_id}.tmp.duckdb"

    for tmp in (research_tmp_path, audit_tmp_path):
        if tmp.exists():
            tmp.unlink()

    try:
        # ------------------------------------------------------------------
        # 1. Read private normalized data & build verified HMAC token maps
        # ------------------------------------------------------------------
        norm_con = duckdb.connect(str(normalized_db_path), read_only=True)
        try:
            norm_run_row = norm_con.execute(
                "SELECT run_id, reference_date FROM normalization_runs LIMIT 1"
            ).fetchone()
            if not norm_run_row:
                raise PrivacyError("normalization_runs metadata table is empty.")
            norm_run_id = str(norm_run_row[0])
            ref_date: date = norm_run_row[1]

            # Build patient map + shift offsets + exact demographic transforms
            patient_rows = norm_con.execute(
                """
                SELECT
                    patient_raw_id,
                    birth_date,
                    death_date,
                    gender,
                    race,
                    ethnicity,
                    marital,
                    state,
                    healthcare_expenses,
                    healthcare_coverage
                FROM norm_patients
                ORDER BY source_row_number
                """
            ).fetchall()

            pat_map: dict[str, str] = {}
            pat_birth: dict[str, date] = {}
            pat_shift: dict[str, int] = {}
            research_patient_rows: list[tuple[Any, ...]] = []
            private_patient_date_rows: list[tuple[Any, ...]] = []

            for (
                raw_id,
                bdate,
                ddate,
                gender,
                race,
                ethnicity,
                marital,
                state,
                hc_exp,
                hc_cov,
            ) in patient_rows:
                raw_id_s = str(raw_id)
                tok = pseudo.patient_token(raw_id_s)
                shift = pseudo.date_shift_offset_days(raw_id_s) if date_shift else 0
                pat_map[raw_id_s] = tok
                pat_birth[raw_id_s] = bdate
                pat_shift[raw_id_s] = shift

                # Exact age at cutoff is invariant under identical shift of bdate & ref_date
                age_cutoff = exact_age_years(bdate, ref_date)
                age_cutoff_band = age_band(max(age_cutoff, 0))
                research_patient_rows.append(
                    (
                        tok,
                        age_cutoff_band,
                        ddate is not None,
                        str(gender),
                        group_race(race),
                        str(ethnicity),
                        str(marital) if marital is not None else None,
                        str(state),
                        expense_band(hc_exp),
                        coverage_band(hc_cov),
                    )
                )
                private_patient_date_rows.append((tok, bdate, ddate, shift))

            assert_no_collisions("patients", pat_map)

            # Collect distinct encounter and payer IDs across all child tables
            enc_raw_set: set[str] = set()
            for tbl in ("norm_conditions", "norm_medications", "norm_observations"):
                for (val,) in norm_con.execute(
                    f"SELECT DISTINCT encounter_raw_id FROM {tbl} WHERE encounter_raw_id IS NOT NULL"
                ).fetchall():
                    enc_raw_set.add(str(val))
            enc_map = {raw: pseudo.encounter_token(raw) or "" for raw in sorted(enc_raw_set)}
            assert_no_collisions("encounters", enc_map)

            payer_raw_set: set[str] = {
                str(r[0])
                for r in norm_con.execute(
                    "SELECT DISTINCT payer_raw_id FROM norm_medications WHERE payer_raw_id IS NOT NULL"
                ).fetchall()
            }
            payer_map = {raw: pseudo.payer_token(raw) or "" for raw in sorted(payer_raw_set)}
            assert_no_collisions("payers", payer_map)

            norm_reject_rows = norm_con.execute(
                """
                SELECT table_name, source_row_number, rule_id, reason_code, detail_safe
                FROM normalization_rejected_rows
                ORDER BY table_name, source_row_number
                """
            ).fetchall()

            expected_counts = {
                "patients": int(norm_con.execute("SELECT count(*) FROM norm_patients").fetchone()[0]),
                "conditions": int(norm_con.execute("SELECT count(*) FROM norm_conditions").fetchone()[0]),
                "medications": int(norm_con.execute("SELECT count(*) FROM norm_medications").fetchone()[0]),
                "observations": int(norm_con.execute("SELECT count(*) FROM norm_observations").fetchone()[0]),
            }
        finally:
            norm_con.close()

        # Pull Phase 3 ingestion audit ledger (non-PII fields only!)
        ing_reject_rows: list[tuple[Any, ...]] = []
        if staging_db_path.exists():
            stg_con = duckdb.connect(str(staging_db_path), read_only=True)
            try:
                ing_reject_rows = stg_con.execute(
                    """
                    SELECT table_name, source_row_number, rule_id, reason_code, detail_safe
                    FROM audit_rejected_rows
                    ORDER BY table_name, source_row_number
                    """
                ).fetchall()
            finally:
                stg_con.close()

        # ------------------------------------------------------------------
        # 2. Build researcher-facing clinical_research.duckdb (tmp file)
        # ------------------------------------------------------------------
        res_con = duckdb.connect(str(research_tmp_path))
        try:
            res_con.execute(f"ATTACH {_sql_lit(str(normalized_db_path))} AS norm (READ_ONLY)")

            # Temp mapping tables via bulk pandas registration (fast columnar load)
            pat_map_df = pd.DataFrame(
                [
                    (raw, pat_map[raw], pat_shift[raw], pat_birth[raw])
                    for raw in pat_map
                ],
                columns=["patient_raw_id", "patient_id", "shift_days", "birth_date"],
            )
            enc_map_df = pd.DataFrame(
                list(enc_map.items()),
                columns=["encounter_raw_id", "encounter_id"],
            )
            payer_map_df = pd.DataFrame(
                list(payer_map.items()),
                columns=["payer_raw_id", "payer_id"],
            )
            res_con.register("_pat_map_df", pat_map_df)
            res_con.register("_enc_map_df", enc_map_df)
            res_con.register("_payer_map_df", payer_map_df)
            res_con.execute(
                "CREATE TEMP TABLE _pat_map AS SELECT patient_raw_id, patient_id, shift_days::INTEGER AS shift_days, birth_date::DATE AS birth_date FROM _pat_map_df"
            )
            res_con.execute(
                "CREATE TEMP TABLE _enc_map AS SELECT encounter_raw_id::VARCHAR AS encounter_raw_id, encounter_id::VARCHAR AS encounter_id FROM _enc_map_df"
            )
            res_con.execute(
                "CREATE TEMP TABLE _payer_map AS SELECT payer_raw_id::VARCHAR AS payer_raw_id, payer_id::VARCHAR AS payer_id FROM _payer_map_df"
            )

            # 1. patients
            patients_df = pd.DataFrame(
                research_patient_rows,
                columns=[
                    "patient_id",
                    "age_band_at_cutoff",
                    "is_deceased",
                    "gender",
                    "race_group",
                    "ethnicity",
                    "marital",
                    "state",
                    "expense_band",
                    "coverage_band",
                ],
            )
            res_con.register("_patients_df", patients_df)
            res_con.execute(
                """
                CREATE TABLE patients (
                    patient_id          VARCHAR PRIMARY KEY,
                    age_band_at_cutoff  VARCHAR NOT NULL,
                    is_deceased         BOOLEAN NOT NULL,
                    gender              VARCHAR NOT NULL,
                    race_group          VARCHAR NOT NULL,
                    ethnicity           VARCHAR NOT NULL,
                    marital             VARCHAR,
                    state               VARCHAR NOT NULL,
                    expense_band        VARCHAR NOT NULL,
                    coverage_band       VARCHAR NOT NULL
                )
                """
            )
            res_con.execute("INSERT INTO patients SELECT * FROM _patients_df")

            # 2. conditions
            res_con.execute(
                """
                CREATE TABLE conditions AS
                SELECT
                    row_number() OVER (ORDER BY c.source_row_number)::BIGINT AS condition_row_id,
                    pm.patient_id,
                    em.encounter_id,
                    (c.start_date + pm.shift_days * INTERVAL 1 DAY)::DATE AS start_date,
                    CASE WHEN c.stop_date IS NULL THEN NULL
                         ELSE (c.stop_date + pm.shift_days * INTERVAL 1 DAY)::DATE
                    END AS stop_date,
                    c.code,
                    c.description,
                    c.data_quality_flag
                FROM norm.norm_conditions c
                JOIN _pat_map pm ON c.patient_raw_id = pm.patient_raw_id
                LEFT JOIN _enc_map em ON c.encounter_raw_id = em.encounter_raw_id
                ORDER BY condition_row_id
                """
            )

            # 3. medications (NO exact cost columns! Exact calendar age computed in SQL)
            res_con.execute(
                f"""
                CREATE TABLE medications AS
                WITH med_with_age AS (
                    SELECT
                        m.*,
                        pm.patient_id,
                        pm.shift_days,
                        em.encounter_id,
                        pym.payer_id,
                        (
                            year(m.start_date) - year(pm.birth_date)
                            - CASE
                                WHEN (month(m.start_date) < month(pm.birth_date))
                                  OR (month(m.start_date) = month(pm.birth_date) AND day(m.start_date) < day(pm.birth_date))
                                THEN 1 ELSE 0
                              END
                        ) AS _age_years
                    FROM norm.norm_medications m
                    JOIN _pat_map pm ON m.patient_raw_id = pm.patient_raw_id
                    LEFT JOIN _enc_map em ON m.encounter_raw_id = em.encounter_raw_id
                    LEFT JOIN _payer_map pym ON m.payer_raw_id = pym.payer_raw_id
                )
                SELECT
                    row_number() OVER (ORDER BY source_row_number)::BIGINT AS medication_row_id,
                    patient_id,
                    encounter_id,
                    payer_id,
                    (start_date + shift_days * INTERVAL 1 DAY)::DATE AS start_date,
                    CASE WHEN stop_date IS NULL THEN NULL
                         ELSE (stop_date + shift_days * INTERVAL 1 DAY)::DATE
                    END AS stop_date,
                    code,
                    description_canonical,
                    generic_name,
                    dispenses,
                    reason_code,
                    reason_description,
                    (_age_years >= {MIN_ADULT_AGE_YEARS}) AS is_adult_at_start,
                    CASE
                        WHEN _age_years < 18 THEN '0-17'
                        WHEN _age_years < 30 THEN '18-29'
                        WHEN _age_years < 40 THEN '30-39'
                        WHEN _age_years < 50 THEN '40-49'
                        WHEN _age_years < 60 THEN '50-59'
                        WHEN _age_years < 70 THEN '60-69'
                        WHEN _age_years < 80 THEN '70-79'
                        ELSE '80+'
                    END AS age_band_at_start,
                    data_quality_flag
                FROM med_with_age
                ORDER BY medication_row_id
                """
            )

            # 4. observations
            res_con.execute(
                """
                CREATE TABLE observations AS
                SELECT
                    row_number() OVER (ORDER BY o.source_row_number)::BIGINT AS observation_row_id,
                    pm.patient_id,
                    em.encounter_id,
                    (o.obs_date + pm.shift_days * INTERVAL 1 DAY)::DATE AS obs_date,
                    o.code,
                    o.canonical_name,
                    o.value_text,
                    o.value_numeric,
                    o.unit_raw,
                    o.unit_normalized,
                    o.unit_status,
                    o.obs_type,
                    o.data_quality_flag
                FROM norm.norm_observations o
                JOIN _pat_map pm ON o.patient_raw_id = pm.patient_raw_id
                LEFT JOIN _enc_map em ON o.encounter_raw_id = em.encounter_raw_id
                ORDER BY observation_row_id
                """
            )

            # 5. Non-identifying pipeline metadata
            res_con.execute(
                """
                CREATE TABLE pipeline_runs (
                    run_id            VARCHAR PRIMARY KEY,
                    run_timestamp_utc VARCHAR NOT NULL,
                    reference_date    DATE NOT NULL,
                    date_shifted      BOOLEAN NOT NULL,
                    schema_version    VARCHAR NOT NULL
                )
                """
            )
            res_con.execute(
                "INSERT INTO pipeline_runs VALUES (?, ?, ?, ?, ?)",
                [run_id, run_ts, ref_date, date_shift, SCHEMA_VERSION],
            )

            res_con.execute(
                """
                CREATE TABLE rule_impact_summary (
                    run_id        VARCHAR NOT NULL,
                    table_name    VARCHAR NOT NULL,
                    rule_id       VARCHAR NOT NULL,
                    category      VARCHAR NOT NULL,
                    affected_rows BIGINT NOT NULL,
                    description   VARCHAR NOT NULL
                )
                """
            )

            rule_summary_rows: list[tuple[str, str, str, str, int, str]] = []
            # Aggregate ingestion + normalization rejections
            agg_rejects: dict[tuple[str, str, str], int] = {}
            for tbl, _, rule_id, reason_code, _ in (*ing_reject_rows, *norm_reject_rows):
                key = (str(tbl), str(rule_id), str(reason_code))
                agg_rejects[key] = agg_rejects.get(key, 0) + 1
            for (tbl, rule_id, reason_code), cnt in sorted(agg_rejects.items()):
                category = "DEDUP" if reason_code == "EXACT_DUPLICATE" else "REJECTED"
                rule_summary_rows.append(
                    (run_id, tbl, rule_id, category, cnt, f"{reason_code}")
                )

            # Aggregate observation DQ & unit normalization flags
            for status, cnt in res_con.execute(
                "SELECT unit_status, count(*)::BIGINT FROM observations WHERE unit_status <> 'CANONICAL' GROUP BY 1 ORDER BY 1"
            ).fetchall():
                rule_summary_rows.append(
                    (run_id, "observations", f"UNIT_{status}", "NORMALIZED", int(cnt), f"unit_status={status}")
                )
            for flag, cnt in res_con.execute(
                "SELECT data_quality_flag, count(*)::BIGINT FROM observations WHERE data_quality_flag <> 'NONE' GROUP BY 1 ORDER BY 1"
            ).fetchall():
                rule_summary_rows.append(
                    (run_id, "observations", f"DQ_{flag}", "FLAGGED", int(cnt), f"data_quality_flag={flag}")
                )
            for tbl in ("conditions", "medications"):
                for flag, cnt in res_con.execute(
                    f"SELECT data_quality_flag, count(*)::BIGINT FROM {tbl} WHERE data_quality_flag <> 'NONE' GROUP BY 1 ORDER BY 1"
                ).fetchall():
                    rule_summary_rows.append(
                        (run_id, tbl, f"DQ_{flag}", "FLAGGED", int(cnt), f"data_quality_flag={flag}")
                    )

            if rule_summary_rows:
                res_con.executemany(
                    "INSERT INTO rule_impact_summary VALUES (?, ?, ?, ?, ?, ?)",
                    rule_summary_rows,
                )

            # Integrity assertions: exact row counts & zero orphan FKs
            actual_counts: dict[str, int] = {}
            for tbl in ("patients", "conditions", "medications", "observations"):
                actual_cnt = int(res_con.execute(f"SELECT count(*) FROM {tbl}").fetchone()[0])
                actual_counts[tbl] = actual_cnt
                if actual_cnt != expected_counts[tbl]:
                    raise PrivacyError(
                        f"Row count mismatch for {tbl}: research={actual_cnt} vs normalized={expected_counts[tbl]}"
                    )
            for tbl in ("conditions", "medications", "observations"):
                orphans = int(
                    res_con.execute(
                        f"SELECT count(*) FROM {tbl} c LEFT JOIN patients p ON c.patient_id = p.patient_id WHERE p.patient_id IS NULL"
                    ).fetchone()[0]
                )
                if orphans != 0:
                    raise PrivacyError(f"Orphan foreign keys detected in {tbl}: {orphans}")

            rare_cell_summary = _build_rare_cell_summary(res_con)

            res_con.execute("DETACH norm")
        finally:
            res_con.close()

        # ------------------------------------------------------------------
        # 3. Build private_audit.duckdb (admin-only, no direct text PII!)
        # ------------------------------------------------------------------
        aud_con = duckdb.connect(str(audit_tmp_path))
        try:
            aud_con.execute(
                """
                CREATE TABLE rejected_rows (
                    table_name        VARCHAR NOT NULL,
                    source_row_number BIGINT NOT NULL,
                    rule_id           VARCHAR NOT NULL,
                    reason_code       VARCHAR NOT NULL,
                    detail_safe       VARCHAR NOT NULL,
                    patient_token     VARCHAR,
                    row_hmac          VARCHAR NOT NULL
                )
                """
            )
            rejected_out = [
                (
                    str(tbl),
                    int(rnum),
                    str(rule_id),
                    str(reason),
                    str(detail),
                    None,
                    pseudo.row_hmac(str(tbl), int(rnum), str(reason)),
                )
                for tbl, rnum, rule_id, reason, detail in (*ing_reject_rows, *norm_reject_rows)
            ]
            if rejected_out:
                rej_df = pd.DataFrame(
                    rejected_out,
                    columns=[
                        "table_name",
                        "source_row_number",
                        "rule_id",
                        "reason_code",
                        "detail_safe",
                        "patient_token",
                        "row_hmac",
                    ],
                )
                aud_con.register("_rej_df", rej_df)
                aud_con.execute("INSERT INTO rejected_rows SELECT * FROM _rej_df")

            aud_con.execute(
                """
                CREATE TABLE private_patient_dates (
                    patient_id        VARCHAR PRIMARY KEY,
                    birth_date        DATE NOT NULL,
                    death_date        DATE,
                    shift_offset_days INTEGER NOT NULL
                )
                """
            )
            ppd_df = pd.DataFrame(
                private_patient_date_rows,
                columns=["patient_id", "birth_date", "death_date", "shift_offset_days"],
            )
            aud_con.register("_ppd_df", ppd_df)
            aud_con.execute(
                "INSERT INTO private_patient_dates SELECT patient_id, birth_date::DATE, death_date::DATE, shift_offset_days::INTEGER FROM _ppd_df"
            )

            aud_con.execute(
                """
                CREATE TABLE private_raw_event_meta (
                    table_name      VARCHAR NOT NULL,
                    row_id          BIGINT NOT NULL,
                    raw_ts_start    VARCHAR,
                    raw_ts_stop     VARCHAR,
                    raw_description VARCHAR
                )
                """
            )
            aud_con.execute(f"ATTACH {_sql_lit(str(normalized_db_path))} AS norm (READ_ONLY)")
            aud_con.execute(
                """
                INSERT INTO private_raw_event_meta
                SELECT
                    'medications',
                    row_number() OVER (ORDER BY source_row_number)::BIGINT,
                    start_raw,
                    stop_raw,
                    description_raw
                FROM norm.norm_medications
                UNION ALL
                SELECT
                    'observations',
                    row_number() OVER (ORDER BY source_row_number)::BIGINT,
                    obs_raw,
                    NULL,
                    description_raw
                FROM norm.norm_observations
                """
            )
            aud_con.execute("DETACH norm")
        finally:
            aud_con.close()

        # ------------------------------------------------------------------
        # 4. Atomic swap into final locations
        # ------------------------------------------------------------------
        os.replace(research_tmp_path, research_db_path)
        os.replace(audit_tmp_path, private_audit_db_path)

        # ------------------------------------------------------------------
        # 5. Automated leak scan across research DB, reports, and logs
        # ------------------------------------------------------------------
        scan_result = run_leak_scan(
            research_db_path=research_db_path,
            normalized_db_path=normalized_db_path,
            reports_dir=reports_dir,
            logs_dir=logs_dir,
            secret_hex=pseudo.secret_hex_for_scan_only(),
        )

        elapsed = round(time.perf_counter() - t0, 3)
        privacy_report_path = reports_dir / "privacy_report.json"
        privacy_report: dict[str, Any] = {
            "run_id": run_id,
            "normalization_run_id": norm_run_id,
            "run_timestamp_utc": run_ts,
            "reference_date": ref_date.isoformat(),
            "date_shifted": date_shift,
            "elapsed_seconds": elapsed,
            "pseudonymization": {
                "algorithm": "HMAC-SHA256",
                "digest_hex_length": 64,
                "domain_separation": ["PAT:", "ENC:", "PAY:", "ROW:", "SHIFT:"],
                "key_source": key_source,
                "key_persisted_in_outputs": False,
                "distinct_patients_tokenized": len(pat_map),
                "distinct_encounters_tokenized": len(enc_map),
                "distinct_payers_tokenized": len(payer_map),
                "collisions_detected": 0,
            },
            "dropped_direct_and_quasi_identifiers": {
                "patients": list(DROPPED_PATIENT_COLUMNS),
                "medications": list(DROPPED_MEDICATION_COLUMNS),
            },
            "research_table_row_counts": actual_counts,
            "rare_cell_summary": rare_cell_summary,
            "leak_scan": scan_result,
            "limitations": [
                "Pseudonymization is NOT anonymization; anyone with both raw dataset and secret HMAC key can re-link tokens.",
                "Longitudinal clinical combinations may remain unique; clinical_research.duckdb must stay behind the k>=10 aggregate API.",
                "Exact counts >= 10 without differential privacy remain theoretically vulnerable to differencing attacks.",
            ],
        }
        privacy_report_path.write_text(json.dumps(privacy_report, indent=2), encoding="utf-8")

        logger.info(
            "phase5_complete",
            extra={
                "run_id": run_id,
                "leak_scan_passed": scan_result["passed"],
                "total_leak_hits": scan_result["total_hits"],
                "date_shift": date_shift,
                "elapsed_seconds": elapsed,
            },
        )

        if not scan_result["passed"]:
            raise PrivacyError(
                f"PRIVACY_LEAK_SCAN_FAILED: failed_checks={scan_result['failed_checks']}, "
                f"total_hits={scan_result['total_hits']}"
            )

        return DeidentificationSummary(
            run_id=run_id,
            normalization_run_id=norm_run_id,
            run_timestamp_utc=run_ts,
            reference_date=ref_date.isoformat(),
            date_shifted=date_shift,
            key_source=key_source,
            elapsed_seconds=elapsed,
            research_db_path=str(research_db_path),
            private_audit_db_path=str(private_audit_db_path),
            privacy_report_path=str(privacy_report_path),
            leak_scan_passed=bool(scan_result["passed"]),
            counts=actual_counts,
        )
    finally:
        for tmp in (research_tmp_path, audit_tmp_path):
            if tmp.exists():
                try:
                    tmp.unlink()
                except OSError:
                    pass
