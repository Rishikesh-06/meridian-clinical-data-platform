"""Integration & privacy security tests for the Phase 7 FastAPI backend."""

from __future__ import annotations

import re

from fastapi.testclient import TestClient

from src.api.main import create_app
from src.api.privacy_guard import (
    QueryDisclosureTracker,
    apply_complementary_suppression,
    suppress_single_count,
)
from src.config import DEFAULT_OUTPUT_DIR

client = TestClient(create_app(DEFAULT_OUTPUT_DIR))
TOKEN_RE = re.compile(r"\b(?:PAT|ENC|PAY)_[0-9A-F]{64}\b")
UUID_RE = re.compile(
    r"\b[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}\b"
)


def _assert_no_identifiers(text: str) -> None:
    assert TOKEN_RE.search(text) is None, "HMAC token leaked in API response"
    assert UUID_RE.search(text) is None, "UUID leaked in API response"


def test_health_and_read_endpoints() -> None:
    for path in (
        "/api/v1/health",
        "/api/v1/overview",
        "/api/v1/research-question",
        "/api/v1/data-quality",
        "/api/v1/privacy-report",
        "/api/v1/methodology",
        "/api/v1/catalog/options",
    ):
        resp = client.get(path)
        assert resp.status_code == 200, f"{path} failed: {resp.text}"
        _assert_no_identifiers(resp.text)

    rq = client.get("/api/v1/research-question").json()
    assert rq["final_eligible_patients"] == 66
    assert rq["funnel"]["total_patients"] == 3539
    assert rq["funnel"]["t2d_patients"] == 382
    assert rq["funnel"]["t2d_and_metformin_patients"] == 215
    assert rq["funnel"]["adult_t2d_metformin_patients"] == 215
    assert rq["funnel"]["adult_t2d_metformin_any_hba1c_after"] == 206
    assert rq["dual_engine_verification"]["all_checks_match"] is True


def test_catalog_hides_rare_codes_lt_10() -> None:
    cat = client.get("/api/v1/catalog/options").json()
    assert all(d["patient_count"] >= 10 for d in cat["diagnoses"])
    assert all(d["patient_count"] >= 10 for d in cat["drugs"])
    assert all(l["patient_count"] >= 10 for l in cat["labs"])
    assert all(d["code"] != "427089005" for d in cat["diagnoses"])


def test_valid_aggregate_query_and_grouped_query() -> None:
    resp = client.post(
        "/api/v1/query/aggregate",
        json={
            "diagnosis_code": "44054006",
            "drug_generic_name": "metformin",
            "group_by": "gender",
        },
        headers={"X-Session-ID": "test-valid-1"},
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["suppressed"] is False
    assert data["count"] == 215
    assert data["groups"] is not None
    _assert_no_identifiers(resp.text)


def test_uniform_suppression_zero_vs_small_cell() -> None:
    zero = suppress_single_count(0)
    one = suppress_single_count(1)
    nine = suppress_single_count(9)
    assert zero == one == nine
    assert zero["suppressed"] is True and zero["count"] is None

    # Live API check on known rare condition (n=1) vs nonexistent code (n=0)
    rare = client.post(
        "/api/v1/query/aggregate",
        json={"diagnosis_code": "427089005"},
        headers={"X-Session-ID": "test-rare"},
    ).json()
    missing = client.post(
        "/api/v1/query/aggregate",
        json={"diagnosis_code": "999999999"},
        headers={"X-Session-ID": "test-missing"},
    ).json()
    assert rare["suppressed"] is True and rare["count"] is None
    assert missing["suppressed"] is True and missing["count"] is None
    assert rare["reason"] == missing["reason"]
    assert rare["message"] == missing["message"]


def test_complementary_suppression_hides_secondary_bucket() -> None:
    rows = [("group_a", 5), ("group_b", 12), ("group_c", 80)]
    out, applied = apply_complementary_suppression(rows, k=10)
    assert applied is True
    by_grp = {r["group"]: r for r in out}
    assert by_grp["group_a"]["suppressed"] is True
    assert by_grp["group_a"]["suppression_type"] == "PRIMARY"
    assert by_grp["group_b"]["suppressed"] is True
    assert by_grp["group_b"]["suppression_type"] == "COMPLEMENTARY"
    assert by_grp["group_c"]["suppressed"] is False


def test_differencing_and_overlapping_query_protection() -> None:
    tracker = QueryDisclosureTracker(k=10)
    base = frozenset(f"P{i}" for i in range(50))
    minus_one = frozenset(f"P{i}" for i in range(49))
    ok1, r1 = tracker.check_and_record("sess-1", {"q": "base"}, base)
    assert ok1 is True and r1 is None
    # Exact repeat is allowed
    ok_rep, _ = tracker.check_and_record("sess-1", {"q": "base"}, base)
    assert ok_rep is True
    # Differing by 1 patient -> blocked!
    ok2, r2 = tracker.check_and_record("sess-1", {"q": "minus1"}, minus_one)
    assert ok2 is False and r2 in ("DIFFERENCING_RISK_SUPPRESSED", "OVERLAPPING_QUERY_SUPPRESSED")


def test_rejects_extra_fields_bad_units_and_sql_injection() -> None:
    # Extra forbidden field -> 422
    r_extra = client.post(
        "/api/v1/query/aggregate",
        json={"diagnosis_code": "44054006", "patient_id": "abc"},
    )
    assert r_extra.status_code == 422

    # SQL injection attempts -> 422
    for bad_payload in (
        {"diagnosis_code": "44054006' OR '1'='1"},
        {"drug_generic_name": "metformin; DROP TABLE patients;--"},
        {"lab_code": "4548-4", "lab_operator": "> 0 OR 1=1--", "lab_value": 5.7, "lab_unit": "%"},
        {"lab_code": "4548-4", "lab_operator": ">", "lab_value": 48, "lab_unit": "mmol/mol"},
    ):
        resp = client.post("/api/v1/query/aggregate", json=bad_payload)
        assert resp.status_code == 422, f"Expected 422 for {bad_payload}, got {resp.status_code}"

    # Verify DB intact after injection attempts
    health = client.get("/api/v1/health").json()
    assert health["status"] == "ok"
    assert health["patients_loaded"] == 3539
