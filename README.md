# Meridian — Clinical Research Platform

**Privacy-by-design clinical data engineering and aggregate research intelligence over 1.89 million synthetic EHR records.**

[![Live Frontend](https://img.shields.io/badge/Live%20App-Vercel-0D9488?style=flat-square)](https://meridian-clinical-data-platform.vercel.app)
[![Live API](https://img.shields.io/badge/API%20Docs-FastAPI-0D1520?style=flat-square)](https://meridian-backend-coral.vercel.app/docs)
[![Tests](https://img.shields.io/badge/pytest-49%20passed-047857?style=flat-square)](#testing)
[![Leak Scan](https://img.shields.io/badge/Leak%20Scan-26%2F26%20PASS-047857?style=flat-square)](#3-privacy--de-identification-srcprivacy)

## Live Deployment

| Service | URL | Status |
|---|---|---|
| **Meridian Web App (Landing + 6-Tab Workspace)** | [meridian-clinical-data-platform.vercel.app](https://meridian-clinical-data-platform.vercel.app) | Live (Vercel) |
| **FastAPI Aggregate Backend (Health)** | [meridian-backend-coral.vercel.app/api/v1/health](https://meridian-backend-coral.vercel.app/api/v1/health) | Live (Read-Only DuckDB) |
| **Interactive API Docs (Swagger UI)** | [meridian-backend-coral.vercel.app/docs](https://meridian-backend-coral.vercel.app/docs) | Live |

> **Important:** The underlying dataset is **100% synthetic** (**Coherent Data Set**, MITRE, CC BY 4.0). Original CSVs, secret keys, and private databases are **never** committed to this public repository. **Pseudonymization is not anonymization.**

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

Verified independently by **DuckDB SQL** (`0.4096s`) and **pure Pandas** (`0.7006s`) with **`0` symmetric difference** across eligible patient tokens, intermediate funnel counts, first metformin dates, and age-eligibility flags. Also verified invariant under deterministic per-patient **`--date-shift`** (`BON-01`: still **`66`**).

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

### Serverless Cloud Hosting (Vercel Dual-Project)
- **Frontend (`frontend/`):** React + Vite + TypeScript + Tailwind CSS + Recharts, deployed on Vercel with SPA rewrites (`frontend/vercel.json`) and `VITE_API_BASE_URL` pointing to the backend.
- **Backend (repo root):** FastAPI Python serverless function (`api/index.py`, `vercel.json`, `requirements-vercel.txt`). Because `clinical_research.duckdb` (`91.51 MiB`) is excluded from the public repo, `src/api/db_bootstrap.py` downloads it on cold start from a **private GitHub Release asset** into `/tmp/` using Python stdlib only, strips auth headers across signed redirects, verifies **exact byte size + SHA-256**, swaps atomically with a thread lock, and opens DuckDB strictly `read_only=True`.

---

## Pipeline Summary

### 1. Ingestion & Validation (`src/ingestion/`)
- Reads all four CSV files strictly as raw strings (`VARCHAR`), preserving `'null'` sentinels verbatim.
- Enforces schema contracts, captures malformed rows, rejects `STOP_BEFORE_START` dates (`70` medication rows), deduplicates exact full-row duplicates (`1,249` observation rows), and asserts exact row-count reconciliation (`source = valid + rejected + deduplicated`) across **1,891,032** source rows.

### 2. Clinical Normalization (`src/normalization/`)
- Preserves literal `YYYY-MM-DD` calendar dates without timezone drift.
- Maps verbose RxNorm descriptions into canonical generic ingredients (`164` raw → `131` generic ingredients, combination-drug ready).
- Standardizes unambiguous UCUM synonyms (`[iU]/L` → `U/L`; `mL/min` → `mL/min/{1.73_m2}` for eGFR).
- **Scientific integrity:** Preserves Globulin (`10834-0`) rows labeled `g/L` (`12,773` rows, range `2.0–3.5`) untouched and flags them `POTENTIAL_MISLABELED_UNIT` instead of fabricating a 10× conversion.
- Retains and flags post-death events (`POST_DEATH_EXPECTED`, `POST_DEATH_TIMEZONE_BOUNDARY`, `POST_DEATH_CLINICAL`).

### 3. Privacy & De-identification (`src/privacy/`)
- Domain-separated full 256-bit **HMAC-SHA256** pseudonymization (`PAT_`, `ENC_`, `PAY_`, `ROW_`, `SHIFT_`).
- Secret key loaded from `CDP_HMAC_SECRET` or gitignored `.secrets/hmac_key` — never logged or persisted in databases or reports.
- Drops **20** direct/quasi-identifier patient columns and **3** exact medication cost floats (`BASE_COST`, `PAYER_COVERAGE`, `TOTALCOST`).
- Automated leak scanner: **26/26 checks PASSED, 0 PII hits** across `clinical_research.duckdb`, `output/reports/*.json`, and `output/logs/*.jsonl`.

### 4. Secure Aggregate API (`src/api/`)
- FastAPI + Pydantic v2 (`extra="forbid"`) + read-only DuckDB with parameterized `?` bindings.
- **No arbitrary SQL**, **no individual patient records**, **no private DB exposure**.
- Enforces `k >= 10` minimum cell threshold with **uniform suppression** (`0` and `1..9` return identical payloads), **complementary suppression** for grouped queries, and in-memory per-session **overlapping/differencing query protection**.
- Strictly sanitizes `X-Session-ID` headers and restricts CORS via `CORS_ALLOWED_ORIGINS`.

**Endpoints:**
- `GET /api/v1/health` · `GET /api/v1/overview` · `GET /api/v1/research-question`
- `GET /api/v1/data-quality` · `GET /api/v1/privacy-report` · `GET /api/v1/methodology`
- `GET /api/v1/catalog/options` *(only codes/drugs with ≥ 10 patients)*
- `POST /api/v1/query/aggregate`

### 5. Meridian Web Experience (`frontend/`)
- **Landing Page (`/`):** Luminous pearl light-glassmorphism editorial landing page with custom animated `HeroStreamViz` SVG (with off-screen pause), live backend metric counters, interactive 5-stage pipeline (`01 Ingest → 05 Query`), interactive RQ-01 funnel, privacy architecture stack, and workspace preview.
- **Six Live Workspace Views (`/workspace/*`):** Overview, RQ-01 Explorer, Data Quality, Privacy Center, Query Explorer, and Methodology.

---

## Setup & Running Locally

### Prerequisites
- Python 3.11+ (tested on Python 3.13.6)
- Node.js 18+ (tested on Node 22.18.0)

### 1. Run the Complete Pipeline (Single Command)
```powershell
pip install -r requirements.txt
python -m src.cli run --data-dir dataset --output-dir output --reference-date 2026-12-27
```
*(Individual commands `ingest`, `normalize`, `deidentify`, and `rq01` are also preserved. Add `--date-shift` for optional deterministic date shifting.)*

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
# Full backend, normalization, privacy, RQ-01, API, bad-input, date-shift & security suite
python -m pytest -v

# Standalone bad-input demonstration report (writes output/reports/bad_input_report.json)
python -m tests.bad_inputs.test_bad_input_demo

# Frontend TypeScript check & production build
Set-Location frontend
npm run build
```

Latest verified results: **`49 passed`** (Python), **`6/6` bad-input scenarios PASS**, **`26/26` leak-scan checks PASS (0 hits)**, and **`0` TypeScript errors** (frontend build).

---

## Submission Documents
- [Project Proposal (PDF)](submission/Meridian_Project_Proposal.pdf) · [DOCX](submission/Meridian_Project_Proposal.docx)
- [One-Page Design & AI Usage Log](submission/ONE_PAGE_DESIGN_AND_AI_LOG.md)
- [Original Problem 3 PDF Compliance Audit](submission/ORIGINAL_PDF_COMPLIANCE_AUDIT.md)
- [Demo Video Script](submission/DEMO_VIDEO_SCRIPT.md) · [Shotlist](submission/DEMO_VIDEO_SHOTLIST.md) · [Checklist](submission/DEMO_VIDEO_CHECKLIST.md)
- [Phase 7.1 Security Audit](docs/SECURITY_AUDIT_PHASE71.md) · [Privacy Design](docs/PRIVACY_DESIGN.md) · [Architecture](docs/ARCHITECTURE.md)

---

## Limitations & Future Scope
- **Limitations:** Uses synthetic clinical data (findings are descriptive, not causal); production deployment requires OIDC/JWT authentication; disclosure tracking currently resets on backend restart; differential privacy noise is not currently implemented.
- **Future Scope:** Production-grade authentication and access control; differential privacy; persistent disclosure protection; support for larger real-world clinical datasets; expanded clinical standards and researcher reporting.

## AI Usage Disclosure
Developed with AI-assisted coding and documentation tools under human architectural direction, verification, and testing. Full details (including what AI got wrong and what was corrected/rejected) are documented in [submission/ONE_PAGE_DESIGN_AND_AI_LOG.md](submission/ONE_PAGE_DESIGN_AND_AI_LOG.md).
