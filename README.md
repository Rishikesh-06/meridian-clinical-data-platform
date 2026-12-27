# Meridian — Clinical Research Platform

**Privacy-by-design clinical data engineering and aggregate research intelligence over 1.89 million synthetic EHR records.**

Meridian transforms four raw, read-only clinical CSV extracts (`patients`, `conditions`, `medications`, `observations`) from the **Coherent Data Set** (synthetic, MITRE, CC BY 4.0) into a verified, de-identified analytical platform backed by DuckDB, independent Pandas verification, a disclosure-protected FastAPI service, and a React/TypeScript research interface.

> **Important:** The underlying dataset is **100% synthetic**. All records are nevertheless processed under strict privacy-engineering controls as if they were protected health information (PHI). **Pseudonymization is not anonymization.**

---

## Key Verified Result (RQ-01)

> *How many patients were aged 18 or older when they started metformin, had type 2 diabetes, and had at least one HbA1c result strictly greater than 5.7% on a calendar day after their first metformin date?*

**Final Answer: `66` distinct patients** (`658` qualifying HbA1c observations)

| Stage | Count |
|---|---:|
| Total patients in de-identified DB | 3,539 |
| Type 2 diabetes (`44054006`) | 382 |
| Type 2 diabetes AND metformin (generic ingredient match) | 215 |
| Age ≥ 18 on first metformin `START` date | 215 |
| Valid HbA1c (`4548-4`, `%`) strictly after first metformin | 206 |
| **HbA1c > 5.7% strictly after first metformin (Final)** | **66** |

Verified independently by **DuckDB SQL** (`0.4096s`) and **pure Pandas** (`0.7006s`) with **`0` symmetric difference** across eligible patient tokens, intermediate funnel counts, first metformin dates, and age-eligibility flags.

---

## Architecture

```text
Raw CSVs (dataset/, read-only, .gitignore'd)
   └─▶ Ingestion & Schema Validation (src/ingestion/)
          ├─▶ private/staging.duckdb
          └─▶ Normalization: literal dates, generic drugs, lab units, flags (src/normalization/)
                 └─▶ private/normalized.duckdb
                        └─▶ Privacy & De-identification: HMAC-SHA256 + PII drop (src/privacy/)
                               ├─▶ private/private_audit.duckdb  (admin-only, never served)
                               └─▶ research/clinical_research.duckdb  (read-only, zero direct PII)
                                      ├─▶ RQ-01 DuckDB SQL + Pandas Verification (src/analytics/)
                                      └─▶ FastAPI Aggregate API, k >= 10 (src/api/)
                                             └─▶ Meridian React + Vite + TS + Tailwind UI (frontend/)
```

---

## Pipeline Summary

### 1. Ingestion & Validation (`src/ingestion/`)
- Reads all four CSV files strictly as raw strings (`VARCHAR`), preventing silent type corruption (`'null'` sentinels preserved verbatim).
- Enforces schema contracts, captures malformed rows, rejects `STOP_BEFORE_START` dates (`70` medication rows), deduplicates exact full-row duplicates (`1,249` observation rows), and asserts exact row-count reconciliation (`source = valid + rejected + deduplicated`).

### 2. Clinical Normalization (`src/normalization/`)
- Preserves literal `YYYY-MM-DD` calendar dates without timezone drift.
- Maps verbose RxNorm descriptions into canonical generic ingredients (`164` raw → `131` generic ingredients, combination-drug ready).
- Standardizes unambiguous UCUM synonyms (`[iU]/L` → `U/L`; `mL/min` → `mL/min/{1.73_m2}` for eGFR).
- **Scientific integrity:** Preserves Globulin (`10834-0`) rows labeled `g/L` (`12,773` rows, range `2.0–3.5`) untouched and flags them `POTENTIAL_MISLABELED_UNIT` instead of fabricating a 10× conversion.
- Retains and flags post-death events (`POST_DEATH_EXPECTED`, `POST_DEATH_TIMEZONE_BOUNDARY`, `POST_DEATH_CLINICAL`).

### 3. Privacy & De-identification (`src/privacy/`)
- Domain-separated full 256-bit **HMAC-SHA256** pseudonymization (`PAT_`, `ENC_`, `PAY_`, `ROW_`, `SHIFT_`).
- Secret key loaded from `CDP_HMAC_SECRET` or gitignored `.secrets/hmac_key` — never logged or persisted in databases or reports.
- Drops **20** direct/quasi-identifier patient columns (`SSN`, `DRIVERS`, `PASSPORT`, names, `ADDRESS`, `CITY`, `COUNTY`, `ZIP`, `LAT`, `LON`, `BIRTHPLACE`, `BIRTHDATE`, `DEATHDATE`, exact `HEALTHCARE_EXPENSES`/`HEALTHCARE_COVERAGE`) and **3** exact medication cost columns (`BASE_COST`, `PAYER_COVERAGE`, `TOTALCOST`).
- Automated leak scanner: **26/26 checks PASSED, 0 PII hits** across `clinical_research.duckdb`, `output/reports/*.json`, and `output/logs/*.jsonl`.

### 4. Secure Aggregate API (`src/api/`)
- FastAPI + Pydantic v2 (`extra="forbid"`) + read-only DuckDB with parameterized `?` bindings.
- **No arbitrary SQL**, **no individual patient records**, **no private DB static mounts**.
- Enforces `k >= 10` minimum cell threshold with **uniform suppression** (`0` and `1..9` return identical payloads), **complementary suppression** for grouped queries, and in-memory per-session **overlapping/differencing query protection**.
- Strictly sanitizes `X-Session-ID` header values and restricts CORS to local frontend origins.

**Endpoints:**
- `GET /api/v1/health`
- `GET /api/v1/overview`
- `GET /api/v1/research-question`
- `GET /api/v1/data-quality`
- `GET /api/v1/privacy-report`
- `GET /api/v1/methodology`
- `GET /api/v1/catalog/options` *(only codes/drugs with ≥ 10 patients)*
- `POST /api/v1/query/aggregate`

### 5. Meridian Dashboard (`frontend/`)
Six editorial views powered live by the backend:
- **Overview** — research briefing, focal `66`-patient finding, reconciliation chart.
- **RQ-01 Explorer** — animated 6-stage progressive cohort funnel, rule inspector, dual-engine check, sensitivity chart.
- **Data Quality** — reconciliation strip, Globulin `10834-0` warning, unit status chart, rule impact ledger.
- **Privacy Center** — architecture flow, `26/26` leak-scan matrix, dropped identifiers, rare-cell posture.
- **Query Explorer** — approved-catalog filter builder, single-dimension grouping chart, suppression banners.
- **Methodology** — 5-stage pipeline timeline, clinical definitions, reproducibility metadata, limitations.

---

## Setup & Running Locally

### Prerequisites
- Python 3.11+ (tested on Python 3.13.6)
- Node.js 18+ (tested on Node 22.18.0)

### 1. Run the Data Pipeline (optional if outputs already exist)
```powershell
pip install -r requirements.txt
python -m src.cli ingest --data-dir dataset --output-dir output
python -m src.cli normalize --output-dir output
python -m src.cli deidentify --output-dir output
python -m src.cli rq01 --output-dir output
```

### 2. Start the FastAPI Backend
```powershell
python -m uvicorn src.api.main:app --host 127.0.0.1 --port 8000
```

### 3. Start the React / Vite Frontend
```powershell
Set-Location frontend
npm install
npm run dev -- --host 127.0.0.1 --port 5173
```
Open **http://127.0.0.1:5173** in your browser.

---

## Testing

```powershell
# Full backend, normalization, privacy, RQ-01, API, and Phase 7.1 security suite
python -m pytest -v

# Frontend TypeScript check & production build
Set-Location frontend
npm run build
```

Latest verified run: **`47 passed in 59.34s`** (Python) and **`0` TypeScript errors** (frontend build).

---

## Security & Known Limitations
- **Synthetic data only:** Derived from the Coherent Data Set; no real patient PHI is present.
- **Pseudonymization ≠ anonymization:** Anyone possessing both the raw CSVs and the HMAC secret key can re-link tokens. `clinical_research.duckdb` is treated as a controlled backend behind the API.
- **Unauthenticated session scope:** Without OIDC/JWT researcher identity, rotating `X-Session-ID` creates a separate disclosure-tracking history. Production deployments must bind disclosure budgets to authenticated users/projects.
- **In-memory disclosure tracker:** Restarting FastAPI resets the rolling differencing window (deliberately avoiding persisting patient-ID cohort sets on disk).
- **No differential privacy noise:** Exact counts `≥ 10` remain theoretically vulnerable to large-scale reconstruction attacks.
- **No causal claims:** RQ-01 is a descriptive observational count.

---

## AI Usage Disclosure
This project was developed with AI-assisted coding and documentation tools (Antigravity / Gemini models) under human architectural direction, review, and verification against real pipeline runs and automated tests. All numerical findings, row counts, and test results are computed dynamically by the repository code.
