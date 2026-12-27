"""Vectorized DuckDB-backed ingestion and validation engine (Phase 3).

Responsibilities:
- Validate required CSV files exist and contain all required schema columns.
- Load all columns as raw VARCHAR strings so no values/sentinels are silently altered.
- Capture malformed CSV lines (wrong column count/quoting) in audit_rejected_rows.
- Run deterministic, vectorized validation checks:
    * exact full-row deduplication (keeps lowest source_row_number)
    * patient primary-key checks (non-empty, unique Id)
    * patient foreign-key checks (non-empty, exists in valid patients)
    * strict calendar-date & timestamp parsing (rejects impossible dates)
    * future-date check against explicit/default reference_date
    * DEATH_BEFORE_BIRTH, STOP_BEFORE_START, EVENT_BEFORE_BIRTHDATE
    * numeric & observation TYPE checks (rejects NaN/Inf/negative/non-integer)
- Preserve original CSV files untouched (read-only).
- Never persist raw patient names, SSNs, addresses, or IDs in audit records or summaries.
- Write staging.duckdb atomically via a temporary file.

- Deferred to Phase 5 (when persistent HMAC-SHA256 key is introduced):
    * `patient_token` and `row_hmac` traceability columns on audit_rejected_rows
    * full pseudonymization of Id/PATIENT, ENCOUNTER, and PAYER
    * de-identification and creation of researcher-facing clinical_research.duckdb
"""

from __future__ import annotations

import csv
import json
import os
import uuid
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

import duckdb

from src.config import (
    DEFAULT_DATA_DIR,
    DEFAULT_OUTPUT_DIR,
    INGESTION_ORDER,
    TABLE_SCHEMAS,
    TableSchema,
)
from src.ingestion.audit_ledger import (
    IngestionError,
    IngestionSummary,
    TableIngestionStats,
)
from src.logging_setup import get_logger

# Regex patterns validated strictly in DuckDB SQL (case-sensitive ISO-8601 forms)
_ISO_DATE_RE = r"^\d{4}-\d{2}-\d{2}$"
_ISO_TS_RE = r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d+)?Z$"
_NONNEG_INT_RE = r"^[0-9]+$"


def _sql_ident(name: str) -> str:
    """Safely double-quote a SQL identifier."""
    return '"' + name.replace('"', '""') + '"'


def _sql_literal(value: str) -> str:
    """Safely single-quote a SQL string literal."""
    return "'" + value.replace("'", "''") + "'"


def _is_valid_date_or_ts_expr(col_sql: str, allow_timestamp: bool) -> str:
    """SQL boolean expression verifying a non-empty string is a real ISO date (or UTC timestamp)."""
    trimmed = f"trim({col_sql})"
    date_ok = f"(regexp_matches({trimmed}, {_sql_literal(_ISO_DATE_RE)}) AND try_cast({trimmed} AS DATE) IS NOT NULL)"
    if not allow_timestamp:
        return date_ok
    ts_ok = (
        f"(regexp_matches({trimmed}, {_sql_literal(_ISO_TS_RE)}) "
        f"AND try_cast(substr({trimmed}, 1, 10) AS DATE) IS NOT NULL "
        f"AND try_cast({trimmed} AS TIMESTAMPTZ) IS NOT NULL)"
    )
    return f"({date_ok} OR {ts_ok})"


def _calendar_date_expr(col_sql: str) -> str:
    """Extract literal calendar date YYYY-MM-DD with zero timezone conversion."""
    return f"try_cast(substr(trim({col_sql}), 1, 10) AS DATE)"


def _is_valid_nonneg_double_expr(col_sql: str) -> str:
    """SQL boolean expression verifying a non-empty string is a finite float >= 0."""
    val = f"try_cast(trim({col_sql}) AS DOUBLE)"
    return f"({val} IS NOT NULL AND isfinite({val}) AND {val} >= 0)"


def _is_valid_finite_double_expr(col_sql: str) -> str:
    """SQL boolean expression verifying a non-empty string is any finite float (incl. negatives)."""
    val = f"try_cast(trim({col_sql}) AS DOUBLE)"
    return f"({val} IS NOT NULL AND isfinite({val}))"


def _is_valid_pos_int_expr(col_sql: str) -> str:
    """SQL boolean expression verifying a non-empty string is an integer >= 1."""
    trimmed = f"trim({col_sql})"
    return f"(regexp_matches({trimmed}, {_sql_literal(_NONNEG_INT_RE)}) AND try_cast({trimmed} AS BIGINT) >= 1)"


def _empty_expr(col_sql: str) -> str:
    return f"({col_sql} IS NULL OR trim({col_sql}) = '')"


def _validate_file_and_header(data_dir: Path, schema: TableSchema) -> tuple[Path, list[str], list[str]]:
    """Validate CSV file exists, is readable, and contains all required header columns.

    Returns (csv_path, header_columns, extra_columns_ignored).
    """
    csv_path = data_dir / schema.filename
    if not csv_path.exists() or not csv_path.is_file():
        raise IngestionError(f"MISSING_REQUIRED_FILE: Required file not found: {csv_path}")

    try:
        with csv_path.open("r", encoding="utf-8-sig", newline="") as f:
            reader = csv.reader(f)
            try:
                header = next(reader)
            except StopIteration as exc:
                raise IngestionError(
                    f"SCHEMA_EMPTY_FILE: File '{schema.filename}' has no header row."
                ) from exc
    except OSError as exc:
        raise IngestionError(f"UNREADABLE_FILE: Cannot read '{csv_path}': {exc}") from exc

    header_clean = [col.strip() for col in header]
    header_set = set(header_clean)
    missing = [col for col in schema.required_columns if col not in header_set]
    if missing:
        raise IngestionError(
            f"SCHEMA_MISSING_COLUMNS: File '{schema.filename}' is missing required columns: {missing}"
        )

    required_set = set(schema.required_columns)
    extra = [col for col in header_clean if col not in required_set]
    return csv_path, header_clean, extra


def _prescreen_csv_widths(
    csv_path: Path,
    expected_width: int,
    tmp_clean_path: Path,
) -> tuple[Path, list[tuple[int, str, str]]]:
    """Verify every CSV data row matches expected header column count (RFC-4180).

    DuckDB's strict_mode=false + ignore_errors=true silently truncates WIDE rows
    and can swallow lines after an unclosed quote. This streaming csv.reader pass
    catches BOTH short and wide rows cleanly with exact 1-based data row numbers.

    Returns (path_to_load_in_duckdb, malformed_records[(row_num, reason_code, detail_safe)]).
    If zero malformed rows exist, returns the original csv_path without copying.
    """
    malformed: list[tuple[int, str, str]] = []
    has_bad = False

    # First pass: inspect without creating any temp file (fast path when file is clean)
    with csv_path.open("r", encoding="utf-8-sig", newline="") as f:
        reader = csv.reader(f, strict=False)
        try:
            next(reader)  # skip header (already validated)
        except StopIteration:
            return csv_path, malformed
        data_row_num = 0
        for row in reader:
            data_row_num += 1
            if len(row) != expected_width:
                has_bad = True
                kind = "TOO_FEW_COLUMNS" if len(row) < expected_width else "TOO_MANY_COLUMNS"
                malformed.append(
                    (data_row_num, "MALFORMED_ROW_WIDTH", f"{kind} expected={expected_width} actual={len(row)}")
                )

    if not has_bad:
        return csv_path, malformed

    # Second pass (only when malformed rows exist): write valid-width rows for DuckDB
    with (
        csv_path.open("r", encoding="utf-8-sig", newline="") as src,
        tmp_clean_path.open("w", encoding="utf-8", newline="") as dst,
    ):
        reader = csv.reader(src, strict=False)
        writer = csv.writer(dst)
        writer.writerow(next(reader))
        for row in reader:
            if len(row) == expected_width:
                writer.writerow(row)
    return tmp_clean_path, malformed


def _load_raw_table(
    con: duckdb.DuckDBPyConnection,
    csv_path: Path,
    schema: TableSchema,
    run_id: str,
    header_cols: list[str],
    private_dir: Path,
) -> tuple[int, int]:
    """Load CSV into temp _raw_<table> with all required columns as VARCHAR.

    Returns (valid_shape_loaded_rows, malformed_csv_rows).
    Malformed rows (short OR wide) are logged into audit_rejected_rows immediately
    without storing raw row contents or silently truncating wide rows.
    """
    raw_table = f"_raw_{schema.name}"
    rejects_table = f"_csv_rejects_{schema.name}"
    scans_table = f"_csv_scans_{schema.name}"
    con.execute(f"DROP TABLE IF EXISTS {_sql_ident(raw_table)}")
    con.execute(f"DROP TABLE IF EXISTS {_sql_ident(rejects_table)}")
    con.execute(f"DROP TABLE IF EXISTS {_sql_ident(scans_table)}")

    tmp_clean_path = private_dir / f"._clean_{schema.name}.csv.tmp"
    load_path, prescreen_malformed = _prescreen_csv_widths(csv_path, len(header_cols), tmp_clean_path)

    if prescreen_malformed:
        con.executemany(
            """
            INSERT INTO audit_rejected_rows
            VALUES (?, ?, ?, 'ING-04', ?, ?)
            """,
            [(run_id, schema.name, rnum, reason, detail) for rnum, reason, detail in prescreen_malformed],
        )

    path_sql = _sql_literal(load_path.resolve().as_posix())
    # Force every column to VARCHAR via explicit columns={...} map built from the validated header.
    # Because malformed widths were already filtered out above, ignore_errors=false guarantees
    # DuckDB cannot silently truncate or swallow any row.
    seen_cols: dict[str, int] = {}
    col_defs: list[str] = []
    for raw_name in header_cols:
        name = raw_name
        if name in seen_cols:
            seen_cols[name] += 1
            name = f"{name}__dup_{seen_cols[raw_name]}"
        else:
            seen_cols[name] = 0
        col_defs.append(f"{_sql_literal(name)}: 'VARCHAR'")
    columns_map_sql = "{" + ", ".join(col_defs) + "}"
    try:
        con.execute(
            f"""
            CREATE TEMP TABLE {_sql_ident(raw_table)} AS
            SELECT
                row_number() OVER () AS _load_seq,
                *
            FROM read_csv(
                {path_sql},
                header=true,
                columns={columns_map_sql},
                auto_detect=false,
                delim=',',
                quote='"',
                escape='"',
                strict_mode=false,
                null_padding=false,
                ignore_errors=false,
                nullstr='__CDP_EMPTY_SENTINEL_NEVER_MATCH__'
            )
            """
        )
    finally:
        if tmp_clean_path.exists():
            tmp_clean_path.unlink()

    malformed_rows = len(prescreen_malformed)

    # Project strictly to required columns + deterministic source_row_number.
    # Convert empty string '' stays '' (since nullstr is set to an impossible sentinel).
    # Note: literal 'null' (like Cause of Death UNITS) is preserved verbatim for Phase 4!
    header_map = {c.strip(): c for c in header_cols}
    proj_cols = ", ".join(
        f"coalesce({_sql_ident(header_map[col])}, '') AS {_sql_ident(col)}"
        for col in schema.required_columns
    )
    clean_raw_table = f"_raw_req_{schema.name}"
    con.execute(f"DROP TABLE IF EXISTS {_sql_ident(clean_raw_table)}")
    con.execute(
        f"""
        CREATE TEMP TABLE {_sql_ident(clean_raw_table)} AS
        SELECT
            CAST(_load_seq AS BIGINT) AS source_row_number,
            {proj_cols}
        FROM {_sql_ident(raw_table)}
        """
    )
    con.execute(f"DROP TABLE IF EXISTS {_sql_ident(raw_table)}")

    loaded_rows = int(con.execute(f"SELECT count(*) FROM {_sql_ident(clean_raw_table)}").fetchone()[0])
    return loaded_rows, malformed_rows


def _materialize_and_audit(
    con: duckdb.DuckDBPyConnection,
    eval_table: str,
    schema: TableSchema,
    run_id: str,
    loaded_rows: int,
    malformed_rows: int,
    extra_cols: list[str],
) -> TableIngestionStats:
    """Split evaluated rows into staged_<table> and audit_rejected_rows, then reconcile counts."""
    staged_table = f"staged_{schema.name}"
    req_cols_sql = ", ".join(_sql_ident(c) for c in schema.required_columns)

    con.execute(f"DROP TABLE IF EXISTS {_sql_ident(staged_table)}")
    con.execute(
        f"""
        CREATE TABLE {_sql_ident(staged_table)} AS
        SELECT source_row_number, {req_cols_sql}
        FROM {_sql_ident(eval_table)}
        WHERE reason_code = 'VALID'
        ORDER BY source_row_number
        """
    )

    con.execute(
        f"""
        INSERT INTO audit_rejected_rows
        SELECT
            {_sql_literal(run_id)} AS run_id,
            {_sql_literal(schema.name)} AS table_name,
            source_row_number,
            rule_id,
            reason_code,
            detail_safe
        FROM {_sql_ident(eval_table)}
        WHERE reason_code <> 'VALID'
        ORDER BY source_row_number
        """
    )

    con.execute(f"DROP TABLE IF EXISTS {_sql_ident(eval_table)}")
    con.execute(f"DROP TABLE IF EXISTS {_sql_ident('_raw_req_' + schema.name)}")

    valid_rows = int(con.execute(f"SELECT count(*) FROM {_sql_ident(staged_table)}").fetchone()[0])
    reason_rows = con.execute(
        """
        SELECT reason_code, count(*)::BIGINT
        FROM audit_rejected_rows
        WHERE run_id = ? AND table_name = ?
        GROUP BY reason_code
        ORDER BY reason_code
        """,
        [run_id, schema.name],
    ).fetchall()
    reason_counts = {str(r[0]): int(r[1]) for r in reason_rows}
    dedup_rows = reason_counts.get("EXACT_DUPLICATE", 0)
    rejected_rows = sum(v for k, v in reason_counts.items() if k != "EXACT_DUPLICATE")
    source_rows = loaded_rows + malformed_rows

    stats = TableIngestionStats(
        table_name=schema.name,
        filename=schema.filename,
        source_rows=source_rows,
        valid_rows=valid_rows,
        rejected_rows=rejected_rows,
        deduplicated_rows=dedup_rows,
        malformed_rows=malformed_rows,
        extra_columns_ignored=tuple(extra_cols),
        rejection_counts_by_reason=reason_counts,
        reconciled=True,
    )
    stats.verify_reconciliation()
    return stats


def _validate_patients(
    con: duckdb.DuckDBPyConnection,
    schema: TableSchema,
    run_id: str,
    ref_date_sql: str,
    loaded_rows: int,
    malformed_rows: int,
    extra_cols: list[str],
) -> TableIngestionStats:
    req_cols = ", ".join(_sql_ident(c) for c in schema.required_columns)
    birth_ok = _is_valid_date_or_ts_expr('"BIRTHDATE"', allow_timestamp=False)
    death_ok = _is_valid_date_or_ts_expr('"DEATHDATE"', allow_timestamp=False)
    birth_dt = _calendar_date_expr('"BIRTHDATE"')
    death_dt = _calendar_date_expr('"DEATHDATE"')
    exp_ok = _is_valid_nonneg_double_expr('"HEALTHCARE_EXPENSES"')
    cov_ok = _is_valid_nonneg_double_expr('"HEALTHCARE_COVERAGE"')

    con.execute(
        f"""
        CREATE TEMP TABLE _eval_patients AS
        WITH ranked AS (
            SELECT
                *,
                row_number() OVER (PARTITION BY {req_cols} ORDER BY source_row_number) AS _exact_rn,
                CASE WHEN trim("Id") <> ''
                     THEN row_number() OVER (PARTITION BY trim("Id") ORDER BY source_row_number)
                     ELSE 1
                END AS _id_rn
            FROM _raw_req_patients
        )
        SELECT
            source_row_number,
            {req_cols},
            CASE
                WHEN _exact_rn > 1 THEN 'DEDUP-01'
                WHEN {_empty_expr('"Id"')} THEN 'ING-05'
                WHEN _id_rn > 1 THEN 'ING-06'
                WHEN {_empty_expr('"BIRTHDATE"')} OR NOT ({birth_ok}) THEN 'DATE-03'
                WHEN NOT ({_empty_expr('"DEATHDATE"')}) AND NOT ({death_ok}) THEN 'DATE-05'
                WHEN {birth_dt} > {ref_date_sql} OR (NOT ({_empty_expr('"DEATHDATE"')}) AND {death_dt} > {ref_date_sql}) THEN 'DATE-09'
                WHEN NOT ({_empty_expr('"DEATHDATE"')}) AND {death_dt} < {birth_dt} THEN 'DATE-08'
                WHEN {_empty_expr('"HEALTHCARE_EXPENSES"')} OR NOT ({exp_ok}) THEN 'VAL-NUM'
                WHEN {_empty_expr('"HEALTHCARE_COVERAGE"')} OR NOT ({cov_ok}) THEN 'VAL-NUM'
                ELSE 'VALID'
            END AS rule_id,
            CASE
                WHEN _exact_rn > 1 THEN 'EXACT_DUPLICATE'
                WHEN {_empty_expr('"Id"')} THEN 'MISSING_PATIENT_ID'
                WHEN _id_rn > 1 THEN 'DUPLICATE_PATIENT_ID'
                WHEN {_empty_expr('"BIRTHDATE"')} OR NOT ({birth_ok}) THEN 'INVALID_DATE'
                WHEN NOT ({_empty_expr('"DEATHDATE"')}) AND NOT ({death_ok}) THEN 'INVALID_DATE'
                WHEN {birth_dt} > {ref_date_sql} OR (NOT ({_empty_expr('"DEATHDATE"')}) AND {death_dt} > {ref_date_sql}) THEN 'FUTURE_DATE'
                WHEN NOT ({_empty_expr('"DEATHDATE"')}) AND {death_dt} < {birth_dt} THEN 'DEATH_BEFORE_BIRTH'
                WHEN {_empty_expr('"HEALTHCARE_EXPENSES"')} OR NOT ({exp_ok}) THEN 'INVALID_NUMERIC'
                WHEN {_empty_expr('"HEALTHCARE_COVERAGE"')} OR NOT ({cov_ok}) THEN 'INVALID_NUMERIC'
                ELSE 'VALID'
            END AS reason_code,
            CASE
                WHEN _exact_rn > 1 THEN 'exact_full_row_duplicate'
                WHEN {_empty_expr('"Id"')} THEN 'column=Id'
                WHEN _id_rn > 1 THEN 'duplicate_primary_key_column=Id'
                WHEN {_empty_expr('"BIRTHDATE"')} OR NOT ({birth_ok}) THEN 'column=BIRTHDATE'
                WHEN NOT ({_empty_expr('"DEATHDATE"')}) AND NOT ({death_ok}) THEN 'column=DEATHDATE'
                WHEN {birth_dt} > {ref_date_sql} THEN 'column=BIRTHDATE'
                WHEN NOT ({_empty_expr('"DEATHDATE"')}) AND {death_dt} > {ref_date_sql} THEN 'column=DEATHDATE'
                WHEN NOT ({_empty_expr('"DEATHDATE"')}) AND {death_dt} < {birth_dt} THEN 'DEATHDATE_before_BIRTHDATE'
                WHEN {_empty_expr('"HEALTHCARE_EXPENSES"')} OR NOT ({exp_ok}) THEN 'column=HEALTHCARE_EXPENSES'
                WHEN {_empty_expr('"HEALTHCARE_COVERAGE"')} OR NOT ({cov_ok}) THEN 'column=HEALTHCARE_COVERAGE'
                ELSE ''
            END AS detail_safe
        FROM ranked
        """
    )
    return _materialize_and_audit(con, "_eval_patients", schema, run_id, loaded_rows, malformed_rows, extra_cols)


def _validate_conditions(
    con: duckdb.DuckDBPyConnection,
    schema: TableSchema,
    run_id: str,
    ref_date_sql: str,
    loaded_rows: int,
    malformed_rows: int,
    extra_cols: list[str],
) -> TableIngestionStats:
    req_cols = ", ".join(_sql_ident(c) for c in schema.required_columns)
    start_ok = _is_valid_date_or_ts_expr('"START"', allow_timestamp=True)
    stop_ok = _is_valid_date_or_ts_expr('"STOP"', allow_timestamp=True)
    start_dt = _calendar_date_expr('"START"')
    stop_dt = _calendar_date_expr('"STOP"')

    con.execute(
        f"""
        CREATE TEMP TABLE _eval_conditions AS
        WITH ranked AS (
            SELECT
                *,
                row_number() OVER (PARTITION BY {req_cols} ORDER BY source_row_number) AS _exact_rn
            FROM _raw_req_conditions
        ),
        joined AS (
            SELECT
                r.*,
                p._pat_id AS _matched_pat_id,
                p._birth_dt AS _pat_birth_dt
            FROM ranked r
            LEFT JOIN (
                SELECT trim("Id") AS _pat_id, try_cast(trim("BIRTHDATE") AS DATE) AS _birth_dt
                FROM staged_patients
            ) p ON trim(r."PATIENT") = p._pat_id
        )
        SELECT
            source_row_number,
            {req_cols},
            CASE
                WHEN _exact_rn > 1 THEN 'DEDUP-01'
                WHEN {_empty_expr('"PATIENT"')} THEN 'FK-01'
                WHEN _matched_pat_id IS NULL THEN 'FK-02'
                WHEN {_empty_expr('"START"')} OR NOT ({start_ok}) THEN 'DATE-03'
                WHEN NOT ({_empty_expr('"STOP"')}) AND NOT ({stop_ok}) THEN 'DATE-05'
                WHEN {start_dt} > {ref_date_sql} THEN 'DATE-09'
                WHEN NOT ({_empty_expr('"STOP"')}) AND {stop_dt} < {start_dt} THEN 'DATE-07'
                WHEN {start_dt} < _pat_birth_dt THEN 'DATE-10'
                ELSE 'VALID'
            END AS rule_id,
            CASE
                WHEN _exact_rn > 1 THEN 'EXACT_DUPLICATE'
                WHEN {_empty_expr('"PATIENT"')} THEN 'MISSING_PATIENT_REF'
                WHEN _matched_pat_id IS NULL THEN 'UNKNOWN_PATIENT'
                WHEN {_empty_expr('"START"')} OR NOT ({start_ok}) THEN 'INVALID_DATE'
                WHEN NOT ({_empty_expr('"STOP"')}) AND NOT ({stop_ok}) THEN 'INVALID_DATE'
                WHEN {start_dt} > {ref_date_sql} THEN 'FUTURE_DATE'
                WHEN NOT ({_empty_expr('"STOP"')}) AND {stop_dt} < {start_dt} THEN 'STOP_BEFORE_START'
                WHEN {start_dt} < _pat_birth_dt THEN 'EVENT_BEFORE_BIRTHDATE'
                ELSE 'VALID'
            END AS reason_code,
            CASE
                WHEN _exact_rn > 1 THEN 'exact_full_row_duplicate'
                WHEN {_empty_expr('"PATIENT"')} THEN 'column=PATIENT'
                WHEN _matched_pat_id IS NULL THEN 'foreign_key_not_found_in_patients'
                WHEN {_empty_expr('"START"')} OR NOT ({start_ok}) THEN 'column=START'
                WHEN NOT ({_empty_expr('"STOP"')}) AND NOT ({stop_ok}) THEN 'column=STOP'
                WHEN {start_dt} > {ref_date_sql} THEN 'column=START'
                WHEN NOT ({_empty_expr('"STOP"')}) AND {stop_dt} < {start_dt} THEN 'code=' || coalesce(trim("CODE"), '')
                WHEN {start_dt} < _pat_birth_dt THEN 'code=' || coalesce(trim("CODE"), '')
                ELSE ''
            END AS detail_safe
        FROM joined
        """
    )
    return _materialize_and_audit(con, "_eval_conditions", schema, run_id, loaded_rows, malformed_rows, extra_cols)


def _validate_medications(
    con: duckdb.DuckDBPyConnection,
    schema: TableSchema,
    run_id: str,
    ref_date_sql: str,
    loaded_rows: int,
    malformed_rows: int,
    extra_cols: list[str],
) -> TableIngestionStats:
    req_cols = ", ".join(_sql_ident(c) for c in schema.required_columns)
    start_ok = _is_valid_date_or_ts_expr('"START"', allow_timestamp=True)
    stop_ok = _is_valid_date_or_ts_expr('"STOP"', allow_timestamp=True)
    start_dt = _calendar_date_expr('"START"')
    stop_dt = _calendar_date_expr('"STOP"')
    both_ts = (
        f"(regexp_matches(trim(\"START\"), {_sql_literal(_ISO_TS_RE)}) "
        f"AND regexp_matches(trim(\"STOP\"), {_sql_literal(_ISO_TS_RE)}))"
    )
    stop_before_start = (
        f"(CASE WHEN {both_ts} "
        f"THEN try_cast(trim(\"STOP\") AS TIMESTAMPTZ) < try_cast(trim(\"START\") AS TIMESTAMPTZ) "
        f"ELSE {stop_dt} < {start_dt} END)"
    )
    base_cost_ok = _is_valid_nonneg_double_expr('"BASE_COST"')
    cov_ok = _is_valid_nonneg_double_expr('"PAYER_COVERAGE"')
    disp_ok = _is_valid_pos_int_expr('"DISPENSES"')
    total_ok = _is_valid_nonneg_double_expr('"TOTALCOST"')

    con.execute(
        f"""
        CREATE TEMP TABLE _eval_medications AS
        WITH ranked AS (
            SELECT
                *,
                row_number() OVER (PARTITION BY {req_cols} ORDER BY source_row_number) AS _exact_rn
            FROM _raw_req_medications
        ),
        joined AS (
            SELECT
                r.*,
                p._pat_id AS _matched_pat_id,
                p._birth_dt AS _pat_birth_dt
            FROM ranked r
            LEFT JOIN (
                SELECT trim("Id") AS _pat_id, try_cast(trim("BIRTHDATE") AS DATE) AS _birth_dt
                FROM staged_patients
            ) p ON trim(r."PATIENT") = p._pat_id
        )
        SELECT
            source_row_number,
            {req_cols},
            CASE
                WHEN _exact_rn > 1 THEN 'DEDUP-01'
                WHEN {_empty_expr('"PATIENT"')} THEN 'FK-01'
                WHEN _matched_pat_id IS NULL THEN 'FK-02'
                WHEN {_empty_expr('"START"')} OR NOT ({start_ok}) THEN 'DATE-03'
                WHEN NOT ({_empty_expr('"STOP"')}) AND NOT ({stop_ok}) THEN 'DATE-05'
                WHEN {start_dt} > {ref_date_sql} THEN 'DATE-09'
                WHEN NOT ({_empty_expr('"STOP"')}) AND {stop_before_start} THEN 'DATE-06'
                WHEN {start_dt} < _pat_birth_dt THEN 'DATE-10'
                WHEN {_empty_expr('"BASE_COST"')} OR NOT ({base_cost_ok}) THEN 'VAL-NUM'
                WHEN {_empty_expr('"PAYER_COVERAGE"')} OR NOT ({cov_ok}) THEN 'VAL-NUM'
                WHEN {_empty_expr('"DISPENSES"')} OR NOT ({disp_ok}) THEN 'VAL-NUM'
                WHEN {_empty_expr('"TOTALCOST"')} OR NOT ({total_ok}) THEN 'VAL-NUM'
                ELSE 'VALID'
            END AS rule_id,
            CASE
                WHEN _exact_rn > 1 THEN 'EXACT_DUPLICATE'
                WHEN {_empty_expr('"PATIENT"')} THEN 'MISSING_PATIENT_REF'
                WHEN _matched_pat_id IS NULL THEN 'UNKNOWN_PATIENT'
                WHEN {_empty_expr('"START"')} OR NOT ({start_ok}) THEN 'INVALID_DATE'
                WHEN NOT ({_empty_expr('"STOP"')}) AND NOT ({stop_ok}) THEN 'INVALID_DATE'
                WHEN {start_dt} > {ref_date_sql} THEN 'FUTURE_DATE'
                WHEN NOT ({_empty_expr('"STOP"')}) AND {stop_before_start} THEN 'STOP_BEFORE_START'
                WHEN {start_dt} < _pat_birth_dt THEN 'EVENT_BEFORE_BIRTHDATE'
                WHEN {_empty_expr('"BASE_COST"')} OR NOT ({base_cost_ok}) THEN 'INVALID_NUMERIC'
                WHEN {_empty_expr('"PAYER_COVERAGE"')} OR NOT ({cov_ok}) THEN 'INVALID_NUMERIC'
                WHEN {_empty_expr('"DISPENSES"')} OR NOT ({disp_ok}) THEN 'INVALID_NUMERIC'
                WHEN {_empty_expr('"TOTALCOST"')} OR NOT ({total_ok}) THEN 'INVALID_NUMERIC'
                ELSE 'VALID'
            END AS reason_code,
            CASE
                WHEN _exact_rn > 1 THEN 'exact_full_row_duplicate'
                WHEN {_empty_expr('"PATIENT"')} THEN 'column=PATIENT'
                WHEN _matched_pat_id IS NULL THEN 'foreign_key_not_found_in_patients'
                WHEN {_empty_expr('"START"')} OR NOT ({start_ok}) THEN 'column=START'
                WHEN NOT ({_empty_expr('"STOP"')}) AND NOT ({stop_ok}) THEN 'column=STOP'
                WHEN {start_dt} > {ref_date_sql} THEN 'column=START'
                WHEN NOT ({_empty_expr('"STOP"')}) AND {stop_before_start} THEN 'code=' || coalesce(trim("CODE"), '')
                WHEN {start_dt} < _pat_birth_dt THEN 'code=' || coalesce(trim("CODE"), '')
                WHEN {_empty_expr('"BASE_COST"')} OR NOT ({base_cost_ok}) THEN 'column=BASE_COST'
                WHEN {_empty_expr('"PAYER_COVERAGE"')} OR NOT ({cov_ok}) THEN 'column=PAYER_COVERAGE'
                WHEN {_empty_expr('"DISPENSES"')} OR NOT ({disp_ok}) THEN 'column=DISPENSES'
                WHEN {_empty_expr('"TOTALCOST"')} OR NOT ({total_ok}) THEN 'column=TOTALCOST'
                ELSE ''
            END AS detail_safe
        FROM joined
        """
    )
    return _materialize_and_audit(con, "_eval_medications", schema, run_id, loaded_rows, malformed_rows, extra_cols)


def _validate_observations(
    con: duckdb.DuckDBPyConnection,
    schema: TableSchema,
    run_id: str,
    ref_date_sql: str,
    loaded_rows: int,
    malformed_rows: int,
    extra_cols: list[str],
) -> TableIngestionStats:
    req_cols = ", ".join(_sql_ident(c) for c in schema.required_columns)
    obs_ok = _is_valid_date_or_ts_expr('"DATE"', allow_timestamp=True)
    obs_dt = _calendar_date_expr('"DATE"')
    type_lower = 'lower(trim("TYPE"))'
    num_ok = _is_valid_finite_double_expr('"VALUE"')

    con.execute(
        f"""
        CREATE TEMP TABLE _eval_observations AS
        WITH ranked AS (
            SELECT
                *,
                row_number() OVER (PARTITION BY {req_cols} ORDER BY source_row_number) AS _exact_rn
            FROM _raw_req_observations
        ),
        joined AS (
            SELECT
                r.*,
                p._pat_id AS _matched_pat_id,
                p._birth_dt AS _pat_birth_dt
            FROM ranked r
            LEFT JOIN (
                SELECT trim("Id") AS _pat_id, try_cast(trim("BIRTHDATE") AS DATE) AS _birth_dt
                FROM staged_patients
            ) p ON trim(r."PATIENT") = p._pat_id
        )
        SELECT
            source_row_number,
            {req_cols},
            CASE
                WHEN _exact_rn > 1 THEN 'DEDUP-01'
                WHEN {_empty_expr('"PATIENT"')} THEN 'FK-01'
                WHEN _matched_pat_id IS NULL THEN 'FK-02'
                WHEN {_empty_expr('"DATE"')} OR NOT ({obs_ok}) THEN 'DATE-03'
                WHEN {obs_dt} > {ref_date_sql} THEN 'DATE-09'
                WHEN {obs_dt} < _pat_birth_dt THEN 'DATE-10'
                WHEN {type_lower} NOT IN ('numeric', 'text') THEN 'VAL-TYPE'
                WHEN {type_lower} = 'numeric' AND {_empty_expr('"VALUE"')} THEN 'NULL-07'
                WHEN {type_lower} = 'numeric' AND NOT ({num_ok}) THEN 'NULL-08'
                ELSE 'VALID'
            END AS rule_id,
            CASE
                WHEN _exact_rn > 1 THEN 'EXACT_DUPLICATE'
                WHEN {_empty_expr('"PATIENT"')} THEN 'MISSING_PATIENT_REF'
                WHEN _matched_pat_id IS NULL THEN 'UNKNOWN_PATIENT'
                WHEN {_empty_expr('"DATE"')} OR NOT ({obs_ok}) THEN 'INVALID_DATE'
                WHEN {obs_dt} > {ref_date_sql} THEN 'FUTURE_DATE'
                WHEN {obs_dt} < _pat_birth_dt THEN 'EVENT_BEFORE_BIRTHDATE'
                WHEN {type_lower} NOT IN ('numeric', 'text') THEN 'INVALID_OBS_TYPE'
                WHEN {type_lower} = 'numeric' AND {_empty_expr('"VALUE"')} THEN 'MISSING_NUMERIC_VALUE'
                WHEN {type_lower} = 'numeric' AND NOT ({num_ok}) THEN 'INVALID_NUMERIC_VALUE'
                ELSE 'VALID'
            END AS reason_code,
            CASE
                WHEN _exact_rn > 1 THEN 'exact_full_row_duplicate'
                WHEN {_empty_expr('"PATIENT"')} THEN 'column=PATIENT'
                WHEN _matched_pat_id IS NULL THEN 'foreign_key_not_found_in_patients'
                WHEN {_empty_expr('"DATE"')} OR NOT ({obs_ok}) THEN 'column=DATE'
                WHEN {obs_dt} > {ref_date_sql} THEN 'column=DATE'
                WHEN {obs_dt} < _pat_birth_dt THEN 'code=' || coalesce(trim("CODE"), '')
                WHEN {type_lower} NOT IN ('numeric', 'text') THEN 'column=TYPE'
                WHEN {type_lower} = 'numeric' AND {_empty_expr('"VALUE"')} THEN 'code=' || coalesce(trim("CODE"), '')
                WHEN {type_lower} = 'numeric' AND NOT ({num_ok}) THEN 'code=' || coalesce(trim("CODE"), '')
                ELSE ''
            END AS detail_safe
        FROM joined
        """
    )
    return _materialize_and_audit(con, "_eval_observations", schema, run_id, loaded_rows, malformed_rows, extra_cols)


_VALIDATORS = {
    "patients": _validate_patients,
    "conditions": _validate_conditions,
    "medications": _validate_medications,
    "observations": _validate_observations,
}


def run_ingestion(
    data_dir: Path = DEFAULT_DATA_DIR,
    output_dir: Path = DEFAULT_OUTPUT_DIR,
    reference_date: date | None = None,
) -> IngestionSummary:
    """Validate and ingest all four clinical CSV files into a private DuckDB staging store.

    Guarantees:
    - Never modifies files inside data_dir.
    - Writes atomically to output/private/staging.duckdb via a temp file.
    - Emits PII-free aggregate JSON report to output/reports/ingestion_summary.json.
    """
    data_dir = Path(data_dir).resolve()
    output_dir = Path(output_dir).resolve()
    if not data_dir.exists() or not data_dir.is_dir():
        raise IngestionError(f"INVALID_DATA_DIR: Dataset directory does not exist: {data_dir}")

    ref_date = reference_date or datetime.now(timezone.utc).date()
    ref_date_sql = f"DATE {_sql_literal(ref_date.isoformat())}"
    run_id = f"ing_{uuid.uuid4().hex[:12]}"
    run_ts = datetime.now(timezone.utc).isoformat()

    private_dir = output_dir / "private"
    reports_dir = output_dir / "reports"
    logs_dir = output_dir / "logs"
    private_dir.mkdir(parents=True, exist_ok=True)
    reports_dir.mkdir(parents=True, exist_ok=True)
    logs_dir.mkdir(parents=True, exist_ok=True)

    logger = get_logger("cdp.ingestion", log_file=logs_dir / "pipeline.jsonl")
    logger.info(
        "Starting Phase 3 ingestion",
        extra={"run_id": run_id, "reference_date": ref_date.isoformat()},
    )

    # Validate ALL files and headers BEFORE opening/writing any database file (fail fast)
    file_plans: dict[str, tuple[Path, list[str], list[str]]] = {}
    warnings: list[str] = []
    for table_name in INGESTION_ORDER:
        schema = TABLE_SCHEMAS[table_name]
        csv_path, header_cols, extra_cols = _validate_file_and_header(data_dir, schema)
        file_plans[table_name] = (csv_path, header_cols, extra_cols)
        if extra_cols:
            msg = f"SCHEMA_EXTRA_COLUMNS in {schema.filename}: ignoring unexpected columns {extra_cols}"
            warnings.append(msg)
            logger.warning(msg, extra={"table": table_name, "extra_columns": extra_cols})

    final_db_path = private_dir / "staging.duckdb"
    tmp_db_path = private_dir / "staging.duckdb.tmp"
    if tmp_db_path.exists():
        tmp_db_path.unlink()

    con: duckdb.DuckDBPyConnection | None = None
    table_stats: dict[str, TableIngestionStats] = {}
    try:
        con = duckdb.connect(str(tmp_db_path))
        con.execute("PRAGMA threads=4")
        con.execute(
            """
            CREATE TABLE ingestion_runs (
                run_id            VARCHAR PRIMARY KEY,
                run_timestamp_utc VARCHAR NOT NULL,
                reference_date    DATE NOT NULL
            )
            """
        )
        con.execute(
            """
            CREATE TABLE audit_rejected_rows (
                run_id            VARCHAR NOT NULL,
                table_name        VARCHAR NOT NULL,
                source_row_number BIGINT NOT NULL,
                rule_id           VARCHAR NOT NULL,
                reason_code       VARCHAR NOT NULL,
                detail_safe       VARCHAR NOT NULL
            )
            """
        )
        con.execute(
            "INSERT INTO ingestion_runs VALUES (?, ?, ?)",
            [run_id, run_ts, ref_date.isoformat()],
        )

        for table_name in INGESTION_ORDER:
            schema = TABLE_SCHEMAS[table_name]
            csv_path, header_cols, extra_cols = file_plans[table_name]
            loaded_rows, malformed_rows = _load_raw_table(con, csv_path, schema, run_id, header_cols, private_dir)
            stats = _VALIDATORS[table_name](
                con, schema, run_id, ref_date_sql, loaded_rows, malformed_rows, extra_cols
            )
            table_stats[table_name] = stats
            logger.info(
                f"Ingested {table_name}",
                extra={
                    "run_id": run_id,
                    "table": table_name,
                    "source_rows": stats.source_rows,
                    "valid_rows": stats.valid_rows,
                    "rejected_rows": stats.rejected_rows,
                    "deduplicated_rows": stats.deduplicated_rows,
                },
            )

        con.execute("CHECKPOINT")
        con.close()
        con = None

        # Atomic swap so a failed run never overwrites a previous good staging database
        os.replace(tmp_db_path, final_db_path)
    except Exception:
        if con is not None:
            con.close()
        if tmp_db_path.exists():
            tmp_db_path.unlink()
        raise

    summary = IngestionSummary(
        run_id=run_id,
        run_timestamp_utc=run_ts,
        reference_date=ref_date.isoformat(),
        staging_db_path=str(final_db_path),
        tables=table_stats,
        warnings=warnings,
        total_source_rows=sum(s.source_rows for s in table_stats.values()),
        total_valid_rows=sum(s.valid_rows for s in table_stats.values()),
        total_rejected_rows=sum(s.rejected_rows for s in table_stats.values()),
        total_deduplicated_rows=sum(s.deduplicated_rows for s in table_stats.values()),
        all_tables_reconciled=all(s.reconciled for s in table_stats.values()),
    )

    summary_path = reports_dir / "ingestion_summary.json"
    summary_path.write_text(json.dumps(summary.to_dict(), indent=2), encoding="utf-8")
    logger.info(
        "Phase 3 ingestion completed",
        extra={
            "run_id": run_id,
            "total_source_rows": summary.total_source_rows,
            "total_valid_rows": summary.total_valid_rows,
            "total_rejected_rows": summary.total_rejected_rows,
            "total_deduplicated_rows": summary.total_deduplicated_rows,
            "summary_path": str(summary_path),
        },
    )
    return summary
