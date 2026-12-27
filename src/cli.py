"""Command-line entry point for the Mini Clinical Data Platform.

Phase 3 exposes the `ingest` command. Later phases will chain normalization,
pseudonymization, research query verification, and reporting onto this CLI.
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import date
from pathlib import Path

from src.analytics.research_query import run_rq01_pipeline
from src.config import DEFAULT_DATA_DIR, DEFAULT_OUTPUT_DIR, DEFAULT_SECRET_KEY_PATH
from src.ingestion.audit_ledger import IngestionError
from src.ingestion.loader import run_ingestion
from src.normalization.pipeline import run_normalization
from src.privacy.pipeline import run_deidentification
from src.privacy.pseudonymizer import PrivacyError


def _parse_iso_date(raw: str) -> date:
    try:
        return date.fromisoformat(raw)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(
            f"Invalid --reference-date '{raw}'. Expected YYYY-MM-DD."
        ) from exc


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m src.cli",
        description="Mini Clinical Data Platform pipeline CLI.",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    ingest_parser = subparsers.add_parser(
        "ingest",
        help="Phase 3: Validate and ingest the four raw clinical CSV files into private staging DuckDB.",
    )
    ingest_parser.add_argument(
        "--data-dir",
        type=Path,
        default=DEFAULT_DATA_DIR,
        help="Directory containing patients.csv, conditions.csv, medications.csv, observations.csv.",
    )
    ingest_parser.add_argument(
        "--output-dir",
        type=Path,
        default=DEFAULT_OUTPUT_DIR,
        help="Output root directory (creates private/, reports/, logs/).",
    )
    ingest_parser.add_argument(
        "--reference-date",
        type=_parse_iso_date,
        default=None,
        help="Optional cutoff date (YYYY-MM-DD) for deterministic future-date checks.",
    )

    norm_parser = subparsers.add_parser(
        "normalize",
        help="Phase 4: Normalize staged records into private normalized.duckdb and emit data quality report.",
    )
    norm_parser.add_argument(
        "--output-dir",
        type=Path,
        default=DEFAULT_OUTPUT_DIR,
        help="Output root directory containing private/staging.duckdb.",
    )

    priv_parser = subparsers.add_parser(
        "deidentify",
        help="Phase 5: Pseudonymize & de-identify into clinical_research.duckdb and private_audit.duckdb, then run leak scan.",
    )
    priv_parser.add_argument(
        "--output-dir",
        type=Path,
        default=DEFAULT_OUTPUT_DIR,
        help="Output root directory containing private/normalized.duckdb.",
    )
    priv_parser.add_argument(
        "--key-path",
        type=Path,
        default=DEFAULT_SECRET_KEY_PATH,
        help="Path to persistent HMAC secret key file (ignored if CDP_HMAC_SECRET env var is set).",
    )
    priv_parser.add_argument(
        "--date-shift",
        action="store_true",
        help="Optional bonus: apply deterministic per-patient HMAC date shift across all 4 tables.",
    )

    rq01_parser = subparsers.add_parser(
        "rq01",
        help="Phase 6: Answer RQ-01 using DuckDB SQL + independent Pandas verification and emit reports.",
    )
    rq01_parser.add_argument(
        "--output-dir",
        type=Path,
        default=DEFAULT_OUTPUT_DIR,
        help="Output root directory containing research/clinical_research.duckdb.",
    )

    run_parser = subparsers.add_parser(
        "run",
        help="End-to-end single-command pipeline: ingest -> normalize -> deidentify -> rq01.",
    )
    run_parser.add_argument(
        "--data-dir",
        type=Path,
        default=DEFAULT_DATA_DIR,
        help="Directory containing patients.csv, conditions.csv, medications.csv, observations.csv.",
    )
    run_parser.add_argument(
        "--output-dir",
        type=Path,
        default=DEFAULT_OUTPUT_DIR,
        help="Output root directory (creates private/, research/, reports/, logs/).",
    )
    run_parser.add_argument(
        "--reference-date",
        type=_parse_iso_date,
        default=None,
        help="Optional cutoff date (YYYY-MM-DD) for deterministic future-date checks.",
    )
    run_parser.add_argument(
        "--key-path",
        type=Path,
        default=DEFAULT_SECRET_KEY_PATH,
        help="Path to persistent HMAC secret key file (ignored if CDP_HMAC_SECRET env var is set).",
    )
    run_parser.add_argument(
        "--date-shift",
        action="store_true",
        help="Optional bonus: apply deterministic per-patient HMAC date shift across all 4 tables.",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    try:
        if args.command == "ingest":
            summary = run_ingestion(
                data_dir=args.data_dir,
                output_dir=args.output_dir,
                reference_date=args.reference_date,
            )
            print(json.dumps(summary.to_dict(), indent=2))
            return 0
        if args.command == "normalize":
            summary = run_normalization(output_dir=args.output_dir)
            print(json.dumps(summary.to_dict(), indent=2))
            return 0
        if args.command == "deidentify":
            summary = run_deidentification(
                output_dir=args.output_dir,
                key_path=args.key_path,
                date_shift=args.date_shift,
            )
            print(json.dumps(summary.to_dict(), indent=2))
            return 0
        if args.command == "rq01":
            report = run_rq01_pipeline(output_dir=args.output_dir)
            print(json.dumps(report, indent=2))
            return 0
        if args.command == "run":
            ing_summary = run_ingestion(
                data_dir=args.data_dir,
                output_dir=args.output_dir,
                reference_date=args.reference_date,
            )
            norm_summary = run_normalization(output_dir=args.output_dir)
            priv_summary = run_deidentification(
                output_dir=args.output_dir,
                key_path=args.key_path,
                date_shift=args.date_shift,
            )
            rq01_report = run_rq01_pipeline(output_dir=args.output_dir)
            combined = {
                "pipeline_status": "complete",
                "ingestion": ing_summary.to_dict(),
                "normalization": norm_summary.to_dict(),
                "deidentification": priv_summary.to_dict(),
                "rq01_final_eligible_patients": rq01_report["final_eligible_patients"],
                "dual_engine_match": rq01_report["dual_engine_comparison"]["all_checks_match"],
                "leak_scan_passed": priv_summary.leak_scan_passed,
            }
            print(json.dumps(combined, indent=2))
            return 0
    except (IngestionError, PrivacyError) as exc:
        print(json.dumps({"error": str(exc)}, indent=2), file=sys.stderr)
        return 2
    except Exception as exc:
        print(json.dumps({"error": f"UNEXPECTED_ERROR: {exc}"}, indent=2), file=sys.stderr)
        return 1
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
