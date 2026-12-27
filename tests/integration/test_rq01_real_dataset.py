"""Integration tests for Phase 6 RQ-01 analytics on the real de-identified database."""

from __future__ import annotations

import json
import re
from pathlib import Path

from src.config import DEFAULT_OUTPUT_DIR

RQ01_JSON = DEFAULT_OUTPUT_DIR / "reports" / "rq01_analytics_report.json"
RQ01_MD = DEFAULT_OUTPUT_DIR / "reports" / "rq01_analytics_report.md"


def test_rq01_reports_exist_and_dual_engine_matches() -> None:
    assert RQ01_JSON.exists(), "Run 'python -m src.cli rq01' first."
    assert RQ01_MD.exists()

    report = json.loads(RQ01_JSON.read_text(encoding="utf-8"))
    assert report["schema_sufficiency"]["sufficient"] is True
    assert report["schema_sufficiency"]["forbidden_pii_columns_present"] == 0
    assert report["dual_engine_comparison"]["all_checks_match"] is True
    assert report["dual_engine_comparison"]["set_symmetric_difference_size"] == 0
    assert (
        report["duckdb_sql"]["funnel"]["final_eligible_patients"]
        == report["pandas_independent"]["funnel"]["final_eligible_patients"]
        == report["final_eligible_patients"]
    )


def test_rq01_reports_contain_zero_patient_tokens_or_uuids() -> None:
    token_re = re.compile(r"\b(?:PAT|ENC|PAY)_[0-9A-F]{64}\b")
    uuid_re = re.compile(
        r"\b[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}\b"
    )
    for path in (RQ01_JSON, RQ01_MD):
        text = path.read_text(encoding="utf-8")
        assert token_re.search(text) is None, f"Token leaked into {path.name}"
        assert uuid_re.search(text) is None, f"UUID leaked into {path.name}"
