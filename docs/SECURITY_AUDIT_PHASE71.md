# Phase 7.1 — Security & Disclosure-Control Audit Report

**Scope:** `src/api/privacy_guard.py`, `src/api/schemas.py`, `src/api/queries.py`, `src/api/main.py`, and researcher-facing outputs.

---

## 1. Test Matrix Results

| ID | Scenario | Result | Notes |
|---|---|---|---|
| **A1** | Repeated identical queries in same session | **PASS** | Allowed deterministically; same canonical SHA-256 signature. |
| **A2** | Equivalent queries with reordered JSON keys | **PASS** | `json.dumps(..., sort_keys=True)` produces identical signatures. |
| **A3** | Overlapping queries differing by `1..9` patients | **PASS** | Uniformly suppressed (`DIFFERENCING_RISK_SUPPRESSED` / `OVERLAPPING_QUERY_SUPPRESSED`). |
| **A4** | Queries across different browser sessions | **LIMITED (Documented)** | Without authenticated researcher identity, `X-Session-ID` rotation creates separate histories. |
| **A5** | `X-Session-ID` header manipulation | **HARDENED & PASS** | Stripped strictly to `[A-Za-z0-9_-]{1,64}` in `src/api/main.py`. |
| **A6** | Backend restart & audit-state persistence | **LIMITED (Documented)** | `QueryDisclosureTracker` is in-memory only; persisting patient-ID sets to disk would create a sensitive cache. Audit log (`api_audit.jsonl`) stores only non-PII query shape + suppression flags. |
| **A7** | Concurrent overlapping queries | **PASS** | Protected by `threading.Lock`; verified under 8-thread `ThreadPoolExecutor`. |
| **A8** | Complementary suppression (multi-bucket) | **PASS** | Suppresses primary cell (`< 10`) AND next smallest cell (≥ 2 hidden). |
| **A9** | Inferring suppressed value via totals | **PASS** | Verified `total - sum(visible_buckets)` combines ≥ 2 suppressed cells and cannot isolate a single suppressed cell. |
| **B1** | SQL injection attempts | **PASS** | Rejected by Pydantic regex/allow-list (`HTTP 422`) and parameterized DuckDB bindings. |
| **B2** | Unexpected JSON fields (`patient_id`, `sql`, `limit`, `offset`, `raw`, `ssn`, `birthdate`) | **PASS** | Rejected cleanly via `ConfigDict(extra="forbid")` (`HTTP 422`). |
| **B3** | Invalid `group_by` dimensions (e.g., `zip`) | **PASS** | Rejected via strict `Literal` allow-list (`HTTP 422`). |
| **B4** | Invalid units / codes (e.g., HbA1c in `mmol/mol`) | **PASS** | Rejected by `EXPECTED_LAB_UNITS` validator (`HTTP 422`). |
| **B5** | Direct HTTP access to private DBs / `.secrets/hmac_key` | **PASS** | All return `HTTP 404`; no static file mounts exposed. |
| **B6** | Individual patient record requests | **PASS** | No row-level endpoint exists; API is strictly aggregate-only. |
| **B7** | Error-message info leakage | **PASS** | Global exception handler emits generic error without stack traces or SQL text. |
| **B8** | CORS restrictions | **PASS** | Untrusted origin (`https://evil.example.com`) receives no `Access-Control-Allow-Origin` header; local dev origin permitted. |

---

## 2. Hardening Change Applied
- **`src/api/main.py`**: Sanitized client-supplied `X-Session-ID` strictly to `[A-Za-z0-9_-]{1,64}` (falling back to `"default"`) to prevent log/header injection.

## 3. Honest Remaining Limitations (Deployment Model)
1. **No authenticated researcher identity:** In this local single-user hackathon deployment, cross-user / rotated-session collusion attacks cannot be prevented solely by `X-Session-ID`. Production deployment **must** bind the disclosure tracker to verified OIDC/JWT user/project identities.
2. **In-memory disclosure history:** Restarting FastAPI resets the rolling differencing window (deliberately avoiding persisting patient-ID cohort sets on disk).
3. **No differential privacy noise:** Exact counts `≥ 10` remain mathematically vulnerable to large-scale reconstruction attacks by a determined adversary over many queries.
4. **Pseudonymization ≠ anonymization:** `clinical_research.duckdb` must remain behind the API and never be distributed publicly.
