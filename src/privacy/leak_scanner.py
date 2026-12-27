"""Automated PII leak scanner for researcher-facing DB, reports, and logs.

All sensitive reference values (raw patient IDs, SSNs, driver's licenses, passports,
full names, HMAC secret key) are inspected purely in memory and NEVER printed or
stored in scan findings — only the check name, target, and hit count are emitted.
"""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

import duckdb

from src.config import (
    EXCLUDED_RESEARCH_MED_COST_COLUMNS,
    FORBIDDEN_RESEARCH_PATIENT_COLUMNS,
)

SSN_REGEX = re.compile(r"\b\d{3}-\d{2}-\d{4}\b")
UUID_REGEX = re.compile(
    r"\b[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}\b"
)

FORBIDDEN_COLUMN_NAMES_LOWER: frozenset[str] = frozenset(
    {
        *(c.lower() for c in FORBIDDEN_RESEARCH_PATIENT_COLUMNS),
        *(c.lower() for c in EXCLUDED_RESEARCH_MED_COST_COLUMNS),
        "base_cost",
        "payer_coverage",
        "total_cost",
        "patient_raw_id",
        "encounter_raw_id",
        "payer_raw_id",
        "birth_date",
        "death_date",
        "healthcare_expenses",
        "healthcare_coverage",
        "raw_ts_start",
        "raw_ts_stop",
    }
)


@dataclass(frozen=True)
class LeakCheckFinding:
    check_name: str
    target: str
    hit_count: int
    passed: bool
    detail: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _extract_pii_probes(normalized_db_path: Path, sample_limit: int = 200) -> dict[str, list[str]]:
    """Load bounded sets of raw PII probe strings from private normalized.duckdb."""
    probes: dict[str, list[str]] = {
        "raw_patient_id": [],
        "ssn": [],
        "drivers": [],
        "passport": [],
        "full_name": [],
    }
    con = duckdb.connect(str(normalized_db_path), read_only=True)
    try:
        rows = con.execute(
            f"""
            SELECT
                patient_raw_id,
                nullif(trim("SSN"), ''),
                nullif(trim("DRIVERS"), ''),
                nullif(trim("PASSPORT"), ''),
                nullif(trim("FIRST"), ''),
                nullif(trim("LAST"), '')
            FROM norm_patients
            ORDER BY source_row_number
            LIMIT {int(sample_limit)}
            """
        ).fetchall()
        for pid, ssn, drv, psp, first, last in rows:
            if pid:
                probes["raw_patient_id"].append(str(pid))
            if ssn:
                probes["ssn"].append(str(ssn))
            if drv:
                probes["drivers"].append(str(drv))
            if psp:
                probes["passport"].append(str(psp))
            if first and last and len(f"{first} {last}") >= 8:
                probes["full_name"].append(f"{first} {last}")
    finally:
        con.close()
    return probes


def _scan_text_files(
    files: list[Path],
    target_label: str,
    probes: dict[str, list[str]],
    secret_hex: str,
) -> list[LeakCheckFinding]:
    """Scan JSON reports or JSONL logs for regex leaks, secret key, and raw PII probes."""
    ssn_hits = 0
    uuid_hits = 0
    secret_hits = 0
    probe_hits: dict[str, int] = {k: 0 for k in probes}
    secret_lower = secret_hex.lower()

    for path in files:
        if not path.is_file():
            continue
        text = path.read_text(encoding="utf-8", errors="replace")
        text_lower = text.lower()
        ssn_hits += len(SSN_REGEX.findall(text))
        uuid_hits += len(UUID_REGEX.findall(text))
        if secret_lower and secret_lower in text_lower:
            secret_hits += 1
        for field_name, values in probes.items():
            for val in values:
                if val in text:
                    probe_hits[field_name] += 1

    findings = [
        LeakCheckFinding(
            check_name="regex_ssn",
            target=target_label,
            hit_count=ssn_hits,
            passed=ssn_hits == 0,
            detail=f"Scanned {len(files)} file(s) for SSN pattern.",
        ),
        LeakCheckFinding(
            check_name="regex_uuid",
            target=target_label,
            hit_count=uuid_hits,
            passed=uuid_hits == 0,
            detail=f"Scanned {len(files)} file(s) for raw UUID pattern.",
        ),
        LeakCheckFinding(
            check_name="hmac_secret_exposure",
            target=target_label,
            hit_count=secret_hits,
            passed=secret_hits == 0,
            detail=f"Scanned {len(files)} file(s) for HMAC secret hex.",
        ),
    ]
    for field_name, count in probe_hits.items():
        findings.append(
            LeakCheckFinding(
                check_name=f"raw_probe_{field_name}",
                target=target_label,
                hit_count=count,
                passed=count == 0,
                detail=f"Checked {len(probes[field_name])} sampled {field_name} values in memory.",
            )
        )
    return findings


def _scan_research_db(
    research_db_path: Path,
    probes: dict[str, list[str]],
    secret_hex: str,
) -> list[LeakCheckFinding]:
    """Scan clinical_research.duckdb schema, token formats, regexes, and secret key."""
    findings: list[LeakCheckFinding] = []
    con = duckdb.connect(str(research_db_path), read_only=True)
    try:
        cols = con.execute(
            """
            SELECT table_name, column_name, data_type
            FROM information_schema.columns
            WHERE table_schema = 'main'
            ORDER BY table_name, ordinal_position
            """
        ).fetchall()

        bad_cols = [
            f"{tbl}.{col}" for tbl, col, _ in cols if col.lower() in FORBIDDEN_COLUMN_NAMES_LOWER
        ]
        findings.append(
            LeakCheckFinding(
                check_name="forbidden_columns",
                target="clinical_research.duckdb",
                hit_count=len(bad_cols),
                passed=len(bad_cols) == 0,
                detail=(
                    "No forbidden PII or exact cost columns present."
                    if not bad_cols
                    else f"Forbidden columns found: {bad_cols}"
                ),
            )
        )

        # Verify all patient_id, encounter_id, payer_id values follow strict HMAC token format
        token_checks = [
            ("patients", "patient_id", r"^PAT_[0-9A-F]{64}$", False),
            ("conditions", "patient_id", r"^PAT_[0-9A-F]{64}$", False),
            ("conditions", "encounter_id", r"^ENC_[0-9A-F]{64}$", True),
            ("medications", "patient_id", r"^PAT_[0-9A-F]{64}$", False),
            ("medications", "encounter_id", r"^ENC_[0-9A-F]{64}$", True),
            ("medications", "payer_id", r"^PAY_[0-9A-F]{64}$", True),
            ("observations", "patient_id", r"^PAT_[0-9A-F]{64}$", False),
            ("observations", "encounter_id", r"^ENC_[0-9A-F]{64}$", True),
        ]
        bad_token_hits = 0
        for tbl, col, pattern, allow_null in token_checks:
            if allow_null:
                bad = con.execute(
                    f"""
                    SELECT count(*) FROM "{tbl}"
                    WHERE "{col}" IS NOT NULL AND NOT regexp_matches("{col}", ?)
                    """,
                    [pattern],
                ).fetchone()[0]
            else:
                bad = con.execute(
                    f"""
                    SELECT count(*) FROM "{tbl}"
                    WHERE "{col}" IS NULL OR NOT regexp_matches("{col}", ?)
                    """,
                    [pattern],
                ).fetchone()[0]
            bad_token_hits += int(bad)
        findings.append(
            LeakCheckFinding(
                check_name="pseudonym_token_format",
                target="clinical_research.duckdb",
                hit_count=bad_token_hits,
                passed=bad_token_hits == 0,
                detail="Verified PAT_/ENC_/PAY_ 64-hex HMAC-SHA256 format across all clinical tables.",
            )
        )

        # Scan all VARCHAR columns in clinical_research.duckdb for SSN regex, UUID regex, and secret hex
        varchar_cols = [(tbl, col) for tbl, col, dtype in cols if "CHAR" in dtype.upper()]
        ssn_hits = 0
        uuid_hits = 0
        secret_hits = 0
        secret_lower = secret_hex.lower()
        for tbl, col in varchar_cols:
            s_cnt = con.execute(
                f'SELECT count(*) FROM "{tbl}" WHERE "{col}" IS NOT NULL AND regexp_matches("{col}", ?)',
                [r"\b\d{3}-\d{2}-\d{4}\b"],
            ).fetchone()[0]
            u_cnt = con.execute(
                f'SELECT count(*) FROM "{tbl}" WHERE "{col}" IS NOT NULL AND regexp_matches("{col}", ?)',
                [r"\b[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}\b"],
            ).fetchone()[0]
            k_cnt = con.execute(
                f'SELECT count(*) FROM "{tbl}" WHERE "{col}" IS NOT NULL AND contains(lower("{col}"), ?)',
                [secret_lower],
            ).fetchone()[0]
            ssn_hits += int(s_cnt)
            uuid_hits += int(u_cnt)
            secret_hits += int(k_cnt)

        findings.extend(
            [
                LeakCheckFinding(
                    check_name="regex_ssn",
                    target="clinical_research.duckdb",
                    hit_count=ssn_hits,
                    passed=ssn_hits == 0,
                    detail=f"Scanned {len(varchar_cols)} VARCHAR column(s) for SSN pattern.",
                ),
                LeakCheckFinding(
                    check_name="regex_uuid",
                    target="clinical_research.duckdb",
                    hit_count=uuid_hits,
                    passed=uuid_hits == 0,
                    detail=f"Scanned {len(varchar_cols)} VARCHAR column(s) for raw UUID pattern.",
                ),
                LeakCheckFinding(
                    check_name="hmac_secret_exposure",
                    target="clinical_research.duckdb",
                    hit_count=secret_hits,
                    passed=secret_hits == 0,
                    detail=f"Scanned {len(varchar_cols)} VARCHAR column(s) for HMAC secret hex.",
                ),
            ]
        )

        # In-memory exact probe check against patients table (serialized safely in DuckDB query)
        probe_hits: dict[str, int] = {k: 0 for k in probes}
        patient_varchars = [col for tbl, col in varchar_cols if tbl == "patients"]
        if patient_varchars:
            concat_expr = " || ' ' || ".join(f'coalesce("{c}", \'\')' for c in patient_varchars)
            for field_name, values in probes.items():
                if not values:
                    continue
                con.execute("CREATE TEMP TABLE _probe (v VARCHAR)")
                con.executemany("INSERT INTO _probe VALUES (?)", [(v,) for v in values])
                hits = con.execute(
                    f"""
                    SELECT count(*)
                    FROM patients p
                    JOIN _probe pr ON contains({concat_expr}, pr.v)
                    """
                ).fetchone()[0]
                con.execute("DROP TABLE _probe")
                probe_hits[field_name] = int(hits)

        for field_name, count in probe_hits.items():
            findings.append(
                LeakCheckFinding(
                    check_name=f"raw_probe_{field_name}",
                    target="clinical_research.duckdb",
                    hit_count=count,
                    passed=count == 0,
                    detail=f"Checked {len(probes[field_name])} sampled {field_name} values in patients table.",
                )
            )
    finally:
        con.close()
    return findings


def run_leak_scan(
    *,
    research_db_path: Path,
    normalized_db_path: Path,
    reports_dir: Path,
    logs_dir: Path,
    secret_hex: str,
    sample_limit: int = 200,
) -> dict[str, Any]:
    """Run automated privacy leak scan across research DB, reports, and logs."""
    probes = _extract_pii_probes(normalized_db_path, sample_limit=sample_limit)
    report_files = sorted(reports_dir.glob("*.json")) if reports_dir.exists() else []
    log_files = sorted(logs_dir.glob("*.jsonl")) if logs_dir.exists() else []

    findings: list[LeakCheckFinding] = []
    findings.extend(_scan_research_db(research_db_path, probes, secret_hex))
    findings.extend(_scan_text_files(report_files, "output/reports/*.json", probes, secret_hex))
    findings.extend(_scan_text_files(log_files, "output/logs/*.jsonl", probes, secret_hex))

    all_passed = all(f.passed for f in findings)
    total_hits = sum(f.hit_count for f in findings)
    return {
        "passed": all_passed,
        "total_checks": len(findings),
        "failed_checks": sum(1 for f in findings if not f.passed),
        "total_hits": total_hits,
        "findings": [f.to_dict() for f in findings],
    }
