# Test Strategy — Mini Clinical Data Platform

Testing focuses on the two highest-weight judging criteria (**Data correctness: 25 pts**, **Privacy & safety: 25 pts**) plus **Bad-input testing** (mandatory demo deliverable). All tests use **pytest** and run without modifying `dataset/` or exposing real patient details.

---

## 1. Test Pyramid & Suites

| Suite | Location | What It Verifies |
|---|---|---|
| **Unit Tests** | `tests/unit/` | Date parsing (literal calendar date, no TZ shift, leap-year age math, `STOP < START`, invalid calendar dates like `2021-02-30`), generic drug extractor (all 161 RxNorm codes, brand stripping, combination drugs, salt stripping), unit normalization (synonyms, Globulin `10834-0` preserved & flagged, `'null'` sentinel), exact full-row vs non-exact med dedup, HMAC-SHA256 determinism/domain separation/collision check. |
| **Synthetic Cohort Edge-Case Tests** | `tests/integration/test_research_edges.py` | Small handcrafted CSV dataset (zero real patient data!) testing every subtle RQ-01 boundary: (a) age 17 years 364 days → **excluded**; (b) age **exactly 18** on birthday → **included**; (c) leap-day birthday edge case; (d) HbA1c **`== 5.7`** → **excluded**; (e) HbA1c **`5.71`** on **same calendar day** as first metformin → **excluded**; (f) HbA1c **`5.71`** on **next calendar day** → **included**; (g) patient with two metformin rows, HbA1c between them → uses **earliest** start date; (h) patient with `44054006` diagnosis **after** metformin → **included** (rule: any date); (i) patient with `15777000` (Prediabetes) only → **excluded**; (j) patient with metformin in `mmol/mol` wrong unit → **rejected**; (k) duplicate exact HbA1c row → counted once; (l) **UTC-boundary timestamp** (`2020-05-01T23:30:00Z` vs `2020-05-02T00:30:00Z`) → literal calendar date rule respected! |
| **Full-Dataset Reconciliation & Dual-Engine Test** | `tests/integration/test_full_pipeline.py` | Runs pipeline on real `dataset/` into a temp output dir. Asserts exact row-count reconciliation (`source = curated + rejected + deduped`) for all 4 tables, asserts **70** `STOP_BEFORE_START` rejections, **1,249** `EXACT_DUPLICATE` observation removals, **12,773** Globulin flags, **0** orphan FKs, **DuckDB SQL == Pandas** on every RQ-01 funnel step. |
| **Reproducibility Test** | `tests/integration/test_reproducibility.py` | Runs pipeline twice with same HMAC key; asserts identical pseudonyms, row counts, RQ-01 result, and report metrics. Also checks different HMAC key produces disjoint pseudonyms with identical RQ-01 result. |
| **Privacy & Leak-Scan Tests** | `tests/privacy/` | Verifies zero forbidden columns in `research.duckdb`, zero raw IDs/names/SSNs/addresses/keys in DB/logs/JSON reports, `k >= 10` suppression, uniform suppression on `0` vs `1..9`, complementary suppression on grouped results, catalog hides codes with `< 10` patients, and SQL-injection payloads rejected cleanly. |
| **API Integration Tests** | `tests/integration/test_api.py` | Uses FastAPI `TestClient` against read-only `research.duckdb`. Tests all 8 endpoints, Pydantic `extra="forbid"`, valid/invalid operators, bad units, and error status codes. |
| **Bad-Input Test Suite (Mandatory Demo)** | `tests/bad_inputs/` | Executes 6 deliberate bad-input scenarios (exceeding the minimum of 3–4), writes structured JSON report (`input`, `expected`, `actual`, `passed`) powering the dashboard's **Bad-Input Tests** page. |

---

## 2. Deliberate Bad-Input Scenarios (6 Scenarios)

Each scenario runs against an isolated temporary dataset copy (never touching `dataset/`) or against the FastAPI `TestClient`:

| # | Scenario | Deliberate Bad Input | Expected Behavior | Verification Metric |
|---:|---|---|---|---|
| **BI-01** | **Wrong Laboratory Unit** | Inject an HbA1c observation (`CODE=4548-4`) with `VALUE=48`, `UNITS='mmol/mol'` (instead of `'%'`). | Rejected during ingestion/normalization into `audit.rejected_rows` with reason `UNEXPECTED_LAB_UNIT`. Must **not** enter `observations` or affect RQ-01 (`48 > 5.7` would falsely inflate count!). | Rejected count increments by 1; `observations` excludes row; RQ-01 unchanged. |
| **BI-02** | **Impossible Calendar Date** | Inject (a) condition with `START='2021-02-30'`, and (b) medication with `START='2021-06-10T10:00:00Z'`, `STOP='2021-06-05T10:00:00Z'`. | Both rejected into `audit.rejected_rows` with `INVALID_DATE` and `STOP_BEFORE_START` respectively. Pipeline completes cleanly without crashing. | Exact 2 rejections logged with clear reasons; curated tables exclude both. |
| **BI-03** | **Unknown Patient Reference (Orphan FK)** | Inject condition & observation rows referencing `PATIENT='00000000-0000-0000-0000-999999999999'` not present in `patients.csv`. | Rejected into `audit.rejected_rows` with reason `UNKNOWN_PATIENT`. Zero orphan records in `research.duckdb`. | Rejected count increments by 2; FK integrity assertion passes. |
| **BI-04** | **Singling-Out / Small-Cell API Query** | `POST /api/v1/query/aggregate` requesting rare condition `CODE=427089005` (*Diabetes from Cystic Fibrosis*, known n=1) OR extra filter `{"patient_id": "..."}`. | Rare query returns **HTTP 403** (suppressed, no count revealed!); `patient_id` field returns **HTTP 422** (`extra="forbid"`). | Zero count leaked; zero patient rows returned. |
| **BI-05** | **SQL Injection Attempt in Query API** | `POST /api/v1/query/aggregate` with `diagnosis_code="44054006' OR '1'='1"`, `drug_generic_name="metformin; DROP TABLE patients;--"`, and `lab_operator="> 0 OR 1=1--"`. | Rejected cleanly by Pydantic validation / parameterized binding (HTTP `422` or zero-leak suppressed response). Database intact afterwards. | `patients` table row count unchanged; no SQL error trace leaked. |
| **BI-06** | **Missing File / Broken Schema** | Run CLI against temp folder missing `observations.csv` OR with `patients.csv` missing required `BIRTHDATE` column. | Pipeline aborts immediately with non-zero exit code and clear structured error message; does **not** overwrite existing good `research.duckdb`. | Exit code != 0; previous output untouched; explicit error reason logged. |

*(Optional bonus test **BI-07** in Phase 10: **Date-Shift Invariance** — run `--date-shift`, verify every patient's dates shifted, verify RQ-01 exact count is identical!)*

---

## 3. Pass / Fail Criteria Before Moving Between Phases

- Every unit & integration test for the active phase must run and pass via `pytest` with actual console output reported.
- Zero hardcoded dataset answers or real patient identifiers anywhere in `src/` or `tests/`.
- All original CSV checksums remain unchanged (read-only verification).
- Any failure or skipped test is explicitly reported — never hidden or fabricated.
