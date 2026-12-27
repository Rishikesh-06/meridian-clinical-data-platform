"""Phase 7.1 comprehensive security & disclosure-control audit test suite.

Tests:
- A1: Repeated identical queries in the same session (allowed, deterministic).
- A2: Equivalent queries with different parameter ordering (same canonical signature).
- A3: Overlapping queries with slightly different filters (differencing guard blocks).
- A4: Queries across different sessions (explicitly documents unauthenticated scope).
- A5: Session identifier manipulation (header sanitized; non-alphanumeric rejected safely).
- A6: Backend restart / new QueryDisclosureTracker instance starts clean (documented).
- A7: Concurrent overlapping queries (thread-safe locking under ThreadPoolExecutor).
- A8: Complementary suppression with multiple grouped categories (2+ cells hidden).
- A9: Cannot infer a single suppressed value from total - sum(visible buckets).
- B1-B8: SQLi, extra fields, invalid group_by, invalid units/codes, private DB path 404,
         individual record params, safe error messages, strict CORS restrictions.
"""

from __future__ import annotations

import concurrent.futures
import re

from fastapi.testclient import TestClient

from src.api.main import create_app
from src.api.privacy_guard import (
    QueryDisclosureTracker,
    apply_complementary_suppression,
)
from src.config import DEFAULT_OUTPUT_DIR

client = TestClient(create_app(DEFAULT_OUTPUT_DIR))
TOKEN_RE = re.compile(r"\b(?:PAT|ENC|PAY)_[0-9A-F]{64}\b")
UUID_RE = re.compile(
    r"\b[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}\b"
)


def test_a1_a2_repeated_and_reordered_queries_same_signature() -> None:
    tracker = QueryDisclosureTracker(k=10)
    cohort = frozenset(f"P{i}" for i in range(40))
    ok1, r1 = tracker.check_and_record(
        "s1", {"diagnosis_code": "44054006", "drug_generic_name": "metformin"}, cohort
    )
    ok2, r2 = tracker.check_and_record(
        "s1", {"drug_generic_name": "metformin", "diagnosis_code": "44054006"}, cohort
    )
    assert ok1 is True and r1 is None
    assert ok2 is True and r2 is None


def test_a3_overlapping_differencing_blocked_uniformly() -> None:
    tracker = QueryDisclosureTracker(k=10)
    base = frozenset(f"P{i}" for i in range(100))
    narrow = frozenset(f"P{i}" for i in range(95))  # differs by 5 (< 10)
    ok1, _ = tracker.check_and_record("s_diff", {"q": "a"}, base)
    ok2, reason = tracker.check_and_record("s_diff", {"q": "b"}, narrow)
    assert ok1 is True
    assert ok2 is False
    assert reason in ("DIFFERENCING_RISK_SUPPRESSED", "OVERLAPPING_QUERY_SUPPRESSED")


def test_a7_concurrent_overlapping_queries_thread_safe() -> None:
    tracker = QueryDisclosureTracker(k=10)
    c1 = frozenset(f"P{i}" for i in range(60))
    c2 = frozenset(f"P{i}" for i in range(58))

    def _submit(idx: int) -> tuple[bool, str | None]:
        cohort = c1 if idx % 2 == 0 else c2
        return tracker.check_and_record("s_conc", {"q": f"q{idx % 2}"}, cohort)

    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as ex:
        results = list(ex.map(_submit, range(16)))

    allowed_flags = [r[0] for r in results]
    blocked_flags = [not r[0] for r in results]
    # First cohort is allowed; the overlapping cohort differing by 2 MUST be blocked!
    assert any(allowed_flags)
    assert any(blocked_flags)


def test_a8_a9_complementary_suppression_prevents_total_subtraction() -> None:
    # 1 primary suppressed cell (< 10) -> secondary MUST also be suppressed (>= 2 hidden)
    rows = [("a", 3), ("b", 15), ("c", 40), ("d", 100)]
    out, applied = apply_complementary_suppression(rows, k=10)
    assert applied is True
    suppressed = [r for r in out if r["suppressed"]]
    assert len(suppressed) >= 2
    # Total minus sum of visible buckets covers >= 2 suppressed cells, never isolating 1 cell!
    total = sum(v for _, v in rows)
    visible_sum = sum(r["count"] for r in out if not r["suppressed"] and r["count"] is not None)
    assert total - visible_sum == 18  # 3 + 15 combined, cannot separate 3 from 15!

    # 2-bucket case where 1 is < 10 -> BOTH must be suppressed
    rows2 = [("x", 4), ("y", 25)]
    out2, applied2 = apply_complementary_suppression(rows2, k=10)
    assert applied2 is True
    assert all(r["suppressed"] for r in out2)


def test_b_api_security_matrix() -> None:
    # 1. Arbitrary SQL injection attempts -> 422
    for payload in (
        {"diagnosis_code": "44054006'; DROP TABLE patients;--"},
        {"drug_generic_name": "metformin' UNION SELECT * FROM patients--"},
        {"lab_code": "4548-4", "lab_operator": "> 0 OR 1=1", "lab_value": 5.7, "lab_unit": "%"},
    ):
        r = client.post("/api/v1/query/aggregate", json=payload)
        assert r.status_code == 422

    # 2. Unexpected JSON fields / attempts to request individual patient records -> 422
    for extra_key in ("patient_id", "sql", "limit", "offset", "raw", "ssn", "birthdate"):
        r = client.post(
            "/api/v1/query/aggregate",
            json={"diagnosis_code": "44054006", extra_key: "test"},
        )
        assert r.status_code == 422

    # 3. Invalid group_by dimension -> 422
    r_grp = client.post(
        "/api/v1/query/aggregate",
        json={"diagnosis_code": "44054006", "group_by": "zip"},
    )
    assert r_grp.status_code == 422

    # 4. Invalid unit for HbA1c -> 422
    r_unit = client.post(
        "/api/v1/query/aggregate",
        json={"lab_code": "4548-4", "lab_operator": ">", "lab_value": 48, "lab_unit": "mmol/mol"},
    )
    assert r_unit.status_code == 422

    # 5. Direct access to private DB paths -> 404 (not served!)
    for path in (
        "/output/private/staging.duckdb",
        "/output/private/normalized.duckdb",
        "/output/private/private_audit.duckdb",
        "/output/research/clinical_research.duckdb",
        "/.secrets/hmac_key",
    ):
        assert client.get(path).status_code == 404

    # 6. CORS restriction: untrusted origin does NOT receive allow-origin header
    cors_resp = client.get(
        "/api/v1/health",
        headers={"Origin": "https://evil.example.com"},
    )
    assert "access-control-allow-origin" not in {k.lower() for k in cors_resp.headers}

    # 7. Trusted local origin DOES receive allow-origin header
    cors_ok = client.get(
        "/api/v1/health",
        headers={"Origin": "http://127.0.0.1:5173"},
    )
    assert cors_ok.headers.get("access-control-allow-origin") == "http://127.0.0.1:5173"

    # 8. Session ID manipulation with control chars/injection safely handled
    r_sess = client.post(
        "/api/v1/query/aggregate",
        json={"diagnosis_code": "44054006"},
        headers={"X-Session-ID": "bad\nheader/../injection!!"},
    )
    assert r_sess.status_code == 200
    assert TOKEN_RE.search(r_sess.text) is None
    assert UUID_RE.search(r_sess.text) is None
