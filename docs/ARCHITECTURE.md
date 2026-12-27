# Architecture — Mini Clinical Data Platform

This document explains how the platform separates **raw ingestion**, **private processing/audit**, **researcher-facing storage**, **query API**, and **React dashboard** so that beginners can understand the flow and security reviewers can verify there are no leakage paths.

---

## 1. High-Level Data Flow

```mermaid
flowchart LR
    CSV["Raw CSVs (dataset/, Read-Only)"] --> ING["Ingestion & Schema Validator"]
    ING --> STG["Raw Staging (DuckDB in-memory / private)"]
    STG --> NORM["Normalization (Dates, Drugs, Units, Dedup, FK)"]
    NORM --> PRIV["Privacy Layer (HMAC-SHA256 + PII Drop + Age Bands)"]
    KEY["Secret HMAC Key (Local Env / Ignored File)"] -.-> PRIV
    PRIV --> RESDB["research.duckdb (Researcher-Facing, No PII)"]
    PRIV --> AUDDB["private_audit.duckdb (Rejected Rows + Raw Flags + Keyed Verification)"]
    RESDB --> API["FastAPI Query API (Read-Only, k>=10, Pydantic, No Arbitrary SQL)"]
    AUDDB --> RPT["Aggregated Non-PII Reports JSON"]
    RPT --> API
    API --> UI["React + Vite + TS + Tailwind + Recharts Dashboard"]
```

### Core Architectural Principle: **Two Separate Databases**
Instead of mixing raw/identifying records with researcher tables in one file, we physically separate storage:

1. **`output/private/private_audit.duckdb`** *(Admin/Pipeline only — NEVER exposed to API, researchers, or GitHub)*:
   - Contains raw-level audit details needed for traceability and debugging: `rejected_rows` (using **non-PII metadata + pseudonymized/hashed row fingerprint**, never raw names/SSNs/addresses!), exact raw timestamps, `BIRTHDATE`/`DEATHDATE` for age verification & date-shift bonus verification, and data-quality flags.
   - Even here, direct text PII (`FIRST`, `LAST`, `ADDRESS`, `SSN`, `DRIVERS`, `PASSPORT`, `LAT`, `LON`) is **never persisted** beyond ephemeral ingestion memory!
2. **`output/research/clinical_research.duckdb`** *(Researcher-facing — API connects `read_only=True`)*:
   - Contains **zero** direct identifiers, **zero** raw `BIRTHDATE`/`DEATHDATE`, **zero** `CITY`/`ZIP`/`COUNTY`/`BIRTHPLACE`/`LAT`/`LON`, **zero** exact healthcare cost floats, **zero** secret keys.
   - Contains only pseudonymized IDs (`PAT_...`, `ENC_...`, `PAY_...`), generalized demographics (`age_band_at_cutoff`, `race_group`, `ethnicity`, `gender`, `marital`, `state`, `is_deceased`, `expense_band`, `coverage_band`), standardized clinical tables, precomputed `is_adult_at_start`, and non-identifying aggregate metadata tables (pipeline summary, normalization counts, DQ flags, privacy scan status).

*(Note: Raw staging tables are loaded ephemerally in-memory or inside a temporary `staging` schema dropped before saving `clinical_research.duckdb` — so the researcher DB never contains a `raw` schema even accidentally!)*

---

## 2. Database Schema Design (DuckDB)

### A. `research.duckdb` (Researcher-Facing — API Read-Only)

```sql
-- 1. Pseudonymized patients (NO direct identifiers, NO exact birth/death dates, NO city/zip/county)
patients (
    patient_id          VARCHAR PRIMARY KEY,  -- PAT_<16-hex HMAC>
    age_band_at_cutoff  VARCHAR NOT NULL,     -- '0-17','18-29',...,'80+'
    is_deceased         BOOLEAN NOT NULL,
    gender              VARCHAR NOT NULL,
    race_group          VARCHAR NOT NULL,     -- 'native'/'other' grouped -> 'other_or_native'
    ethnicity           VARCHAR NOT NULL,
    marital             VARCHAR,              -- NULL allowed
    state               VARCHAR NOT NULL,
    expense_band        VARCHAR NOT NULL,     -- coarse bucket
    coverage_band       VARCHAR NOT NULL      -- coarse bucket
)

-- 2. Normalized conditions
conditions (
    condition_row_id    BIGINT PRIMARY KEY,   -- surrogate sequential key (not PII)
    patient_id          VARCHAR NOT NULL,     -- FK -> patients.patient_id
    encounter_id        VARCHAR,              -- ENC_<16-hex HMAC>
    start_date          DATE NOT NULL,        -- YYYY-MM-DD (shifted if bonus enabled)
    stop_date           DATE,                 -- NULL if ongoing
    code                VARCHAR NOT NULL,     -- SNOMED CT
    description         VARCHAR NOT NULL,
    data_quality_flag   VARCHAR NOT NULL      -- 'NONE' | 'POST_DEATH_*'
)

-- 3. Normalized medications (exact cost columns excluded for data minimization)
medications (
    medication_row_id     BIGINT PRIMARY KEY,
    patient_id            VARCHAR NOT NULL,   -- FK -> patients.patient_id
    encounter_id          VARCHAR,            -- ENC_<64-hex HMAC>
    payer_id              VARCHAR,            -- PAY_<64-hex HMAC>
    start_date            DATE NOT NULL,
    stop_date             DATE,
    code                  VARCHAR NOT NULL,   -- RxNorm
    description_canonical VARCHAR NOT NULL,   -- lower/trimmed description
    generic_name          VARCHAR NOT NULL,   -- normalized generic (e.g. 'metformin')
    dispenses             INTEGER NOT NULL,
    reason_code           VARCHAR,
    reason_description    VARCHAR,
    is_adult_at_start     BOOLEAN NOT NULL,   -- computed from exact BIRTHDATE in private layer
    age_band_at_start     VARCHAR NOT NULL,   -- coarse bracket
    data_quality_flag     VARCHAR NOT NULL    -- 'NONE' | 'POST_DEATH_TIMEZONE_BOUNDARY' | 'POST_DEATH_CLINICAL'
)

-- 4. Normalized observations
observations (
    observation_row_id  BIGINT PRIMARY KEY,
    patient_id          VARCHAR NOT NULL,     -- FK -> patients.patient_id
    encounter_id        VARCHAR,              -- ENC_<16-hex HMAC>, NULL for DALY/QALY/QOLS
    obs_date            DATE NOT NULL,
    code                VARCHAR NOT NULL,     -- LOINC / DALY / QALY / QOLS
    canonical_name      VARCHAR NOT NULL,
    value_text          VARCHAR NOT NULL,
    value_numeric       DOUBLE,               -- NULL if TYPE='text'
    unit_raw            VARCHAR,              -- preserved verbatim (NULL for '' or literal 'null')
    unit_normalized     VARCHAR,              -- only unambiguous synonyms mapped
    unit_status         VARCHAR NOT NULL,     -- 'CANONICAL'|'SYNONYM_MAPPED'|'FLAGGED_SUSPECTED_MISLABEL'|...
    obs_type            VARCHAR NOT NULL,     -- 'numeric' | 'text'
    data_quality_flag   VARCHAR NOT NULL      -- 'NONE'|'POST_DEATH_EXPECTED'|'POST_DEATH_CLINICAL'|'POTENTIAL_MISLABELED_UNIT'
)

-- 5. Non-identifying pipeline metadata (powers dashboard safely)
pipeline_runs (
    run_id              VARCHAR PRIMARY KEY,
    run_timestamp_utc   VARCHAR NOT NULL,
    reference_date      DATE NOT NULL,
    date_shifted        BOOLEAN NOT NULL,
    schema_version      VARCHAR NOT NULL
)

rule_impact_summary (
    run_id              VARCHAR NOT NULL,
    table_name          VARCHAR NOT NULL,
    rule_id             VARCHAR NOT NULL,
    category            VARCHAR NOT NULL,     -- 'REJECTED'|'DEDUP'|'NORMALIZED'|'FLAGGED'
    affected_rows       BIGINT NOT NULL,
    description         VARCHAR NOT NULL
)
```

### B. `private_audit.duckdb` (Internal Only — Never Exposed)

| Table | Permitted Contents | Forbidden Contents |
|---|---|---|
| `rejected_rows` | `table_name`, `source_row_number`, `reason_code`, `rule_id`, `detail_safe` (e.g., `code=855332`), `patient_token` (`PAT_...` in Phase 5), `row_hmac` (HMAC-SHA256 traceability digest in Phase 5) | Raw patient names, SSN, DRIVERS, PASSPORT, ADDRESS, CITY, ZIP, LAT, LON, raw `patients.Id` |
| `private_patient_dates` | `patient_id` (`PAT_...`), `birth_date`, `death_date`, `shift_offset_days` (0 if unshifted) | Raw `Id`, names, SSN, addresses, coordinates |
| `private_raw_event_meta` | `table_name`, `row_id`, `raw_ts_start`, `raw_ts_stop`, `raw_description` | Direct PII |
| `research_verification` | Dual-engine comparison results (DuckDB vs Pandas funnel counts & pass/fail) | Patient-level rows |

> **What about a reverse mapping from `PAT_...` back to raw `Id`?**
> Not needed for research queries or traceability checks. Because HMAC-SHA256 is deterministic with the persistent secret key, re-running the pipeline always produces the same `PAT_...`. If a regulated entity *ever* needed re-identification, that mapping would live in a separate HSM/encrypted vault (`output/private/id_vault/`), never inside `research.duckdb` or the API container.

---

## 3. Repository Structure

```text
ClinicalDataPlatform/
├── dataset/                    # Original 4 CSVs (read-only, .gitignore)
├── src/
│   ├── __init__.py
│   ├── config.py               # Schema contracts, SNOMED/LOINC/unit maps, k=10 constant, path settings
│   ├── logging_setup.py        # Structured JSON logger with PII-stripping safety filter
│   ├── cli.py                  # Single-command runner: `python -m src.cli --data-dir dataset`
│   ├── ingestion/
│   │   ├── loader.py           # File/schema validation, raw string loading, malformed row capture
│   │   └── audit_ledger.py     # Typed rejected_rows recorder & row-reconciliation checker
│   ├── normalization/
│   │   ├── dates.py            # Literal calendar-date extraction, STOP<START, post-death flagging
│   │   ├── drugs.py            # Generic RxNorm drug name extractor (deterministic, salt-aware)
│   │   ├── units.py            # Lab unit canonicalization + Globulin anomaly flag + unexpected unit check
│   │   └── dedup.py            # Exact full-row deduplication + FK validation + rule counters
│   ├── privacy/
│   │   ├── pseudonymizer.py    # Persistent HMAC-SHA256 key loader/generator + PAT/ENC/PAY tokenizers
│   │   ├── deidentify.py       # PII column dropper, age_band/race_group/expense_band transforms
│   │   ├── date_shift.py       # (Bonus phase) Per-patient deterministic day-shift verification
│   │   └── leak_scanner.py     # Automated scan checking outputs/logs/DBs contain zero raw PII
│   ├── storage/
│   │   └── duckdb_store.py     # Creates research.duckdb & private_audit.duckdb cleanly (atomic swap)
│   ├── analytics/
│   │   ├── research_query.py   # DuckDB SQL + independent Pandas implementation of RQ-01
│   │   └── reports.py          # Generates safe aggregate JSON reports (DQ, privacy, pipeline summary)
│   └── api/
│       ├── main.py             # FastAPI app, CORS, exception handlers, read-only DuckDB connection
│       ├── schemas.py          # Strict Pydantic v2 request/response models (allow-listed operators)
│       ├── queries.py          # Parameterized aggregate queries only (NO string interpolation SQL)
│       └── privacy_guard.py    # k>=10 enforcement + uniform suppression + query audit log
├── tests/
│   ├── unit/                   # Dates, drugs, units, dedup, HMAC, age math
│   ├── integration/            # Full pipeline on synthetic mini-dataset, dual-engine RQ-01 match
│   ├── privacy/                # Leak scanner, k<10 suppression, zero-vs-small-cell check
│   └── bad_inputs/             # Deliberate bad-input test harness (6 scenarios)
├── frontend/                   # React + Vite + TypeScript + Tailwind + Recharts (Phase 9)
├── docs/                       # Phase 2 specs + final 1-page design doc + AI log
├── output/                     # Generated DBs & JSON reports (.gitignore for private/ & DBs)
└── requirements.txt
```

---

## 4. API Design (FastAPI + Pydantic v2)

All endpoints are **read-only**, return **aggregates or non-PII metadata only**, use **strict Pydantic validation** (`extra="forbid"`), and use **parameterized DuckDB queries** (never f-string SQL with user input).

| Method & Endpoint | Purpose | Request Validation | Privacy Guard |
|---|---|---|---|
| `GET /api/v1/health` | Liveness + DB loaded status | None | No patient data |
| `GET /api/v1/overview` | Pipeline summary, row counts, ingestion/rejection totals, normalization counts | None | Aggregate counts only |
| `GET /api/v1/research-question` | RQ-01 result + step-by-step funnel + dual-engine verification status | None | Funnel steps `< 10` suppressed |
| `GET /api/v1/data-quality` | Data quality report: Globulin flag, post-death flags, dedup, multi-unit codes, missingness | None | Aggregate counts & medical codes only |
| `GET /api/v1/privacy-report` | Pseudonymization status, leak-scan pass/fail, rare-cell summary, PII dropped list | None | Zero raw values or IDs |
| `GET /api/v1/bad-input-tests` | Structured results from bad-input test harness | None | Synthetic test fixtures only |
| `GET /api/v1/catalog/options` | Allowed filter codes/names for UI dropdowns (`diagnoses`, `labs`, `drugs`) | Optional `kind` enum | **Only return codes/drugs with `patient_count >= 10`!** (Prevents enumerating rare 1-patient conditions!) |
| `POST /api/v1/query/aggregate` | Count distinct patients by diagnosis, lab threshold, and/or drug (optionally grouped by `gender`, `age_band`, `ethnicity`, `race_group`) | Strict Pydantic model (see below) | Enforce `k >= 10` with **uniform suppression response** (`count < 10`, incl. `0`, returns suppressed — see `PRIVACY_DESIGN.md`!) |

### Request Schema: `POST /api/v1/query/aggregate`
```json
{
  "diagnosis_code": "44054006",
  "drug_generic_name": "metformin",
  "lab_code": "4548-4",
  "lab_operator": ">",
  "lab_value": 5.7,
  "lab_unit": "%",
  "group_by": "age_band_at_cutoff"
}
```
- At least one clinical filter (`diagnosis_code`, `drug_generic_name`, or `lab_code`) must be provided.
- `lab_operator` is a strict `Literal[">", ">=", "<", "<=", "="]` allow-list (never arbitrary SQL!).
- `lab_unit` is validated against `EXPECTED_LAB_UNITS` when `lab_code` is provided (e.g., requesting `4548-4` in `mmol/mol` returns HTTP `422`).
- `group_by` is a strict `Literal["none", "gender", "age_band_at_cutoff", "ethnicity", "race_group"]`. **At most ONE `group_by` dimension** per query (reduces intersection slicing attacks).
- **Explicitly rejected parameters (`extra="forbid"`):** `patient_id`, `sql`, `limit`, `offset`, `raw`, `name`, `ssn`, `address`, `birthdate` → HTTP `422`.
- **Suppressed response (`count < 10`):** HTTP `403` (or `200` with `suppressed: true, count: null` for grouped rows where individual buckets `< 10` are suppressed — we will also suppress complementary buckets if needed so a suppressed bucket can't be subtracted from a total!).

---

## 5. Frontend Dashboard Structure (Phase 9 — React + Vite + TS + Tailwind + Recharts)

| Page / Tab | Purpose | Key Visuals |
|---|---|---|
| **1. Overview** | Executive summary & pipeline health | KPI cards (patients, total records, rejected, deduped, privacy status), row-reconciliation stacked bar chart |
| **2. Research Question** | RQ-01 headline answer & cohort funnel | Dynamic count badge, horizontal funnel chart (Diabetes → Metformin → Age ≥ 18 → HbA1c > 5.7% after start), DuckDB vs Pandas verification badge |
| **3. Data Quality** | Normalization, rejections & anomalies | Rule-impact bar chart, rejected-rows reason breakdown, Globulin `10834-0` warning card, post-death classification table, multi-unit lab status table |
| **4. Privacy & Safety** | Proof of de-identification & risk posture | PII columns dropped checklist, automated leak-scan PASS/FAIL table, rare-cell risk summary, honest limitations summary |
| **5. Aggregate Query Explorer** | Safe researcher query builder | Dropdowns populated from `>= 10` catalog only, lab threshold form, single `group_by` Recharts bar chart, clean suppressed-cell error banner when `< 10` |
| **6. Bad-Input Tests** | Live proof of pipeline resilience | Scenario cards showing Input, Expected Behavior, Actual Response, Status (`PASS`/`FAIL`) for all 6 deliberate bad inputs |

**Design guardrails:** Responsive layout, light clinical slate/teal palette, clear loading/error/empty states, zero individual patient tables anywhere in the UI.

---

## 6. One-Command CLI Execution

```bash
python -m src.cli --data-dir dataset --output-dir output
```
Optional flags:
- `--reference-date YYYY-MM-DD` (deterministic cutoff date for future-date checks & `age_band_at_cutoff`, avoiding clock drift on re-runs)
- `--date-shift` (optional bonus mode: shifts every patient's dates across all 4 tables by a deterministic HMAC-derived offset and verifies RQ-01 is unchanged!)
- `--run-bad-input-tests` (runs deliberate bad-input suite into a temp directory and saves `output/reports/bad_input_report.json`)
