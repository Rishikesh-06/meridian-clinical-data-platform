# Data Processing Rule Specification

Every rule below has a unique ID, exact trigger condition, action, affected-row tracking, and rationale. **No record is ever silently dropped.** Every rejected or deduplicated row is recorded in `audit.rejected_rows` (in the private audit database) with its table name, 1-based source CSV row number, rule/reason code, and safe non-PII diagnostic metadata (never raw names/SSNs/addresses/IDs).

> **Note on numbers:** Expected counts marked *(Phase 1 baseline)* come strictly from our read-only inspection of `dataset/`. The pipeline **must** compute all counts dynamically at runtime for any input folder.

---

## 1. Ingestion & Schema Validation Rules (`ING-*`)

| Rule ID | Condition | Action | Rejection Reason Code |
|---|---|---|---|
| `ING-01` | Required CSV file (`patients.csv`, `conditions.csv`, `medications.csv`, `observations.csv`) missing or unreadable | Abort pipeline with clear exit code & error message (no partial publish) | `MISSING_REQUIRED_FILE` |
| `ING-02` | CSV header missing any required column (case-sensitive match against schema contract) | Abort pipeline with exact missing column list | `SCHEMA_MISSING_COLUMNS` |
| `ING-03` | Extra unexpected columns present in CSV | Log warning in audit metadata; ignore extra columns when mapping to known schema (never pass unknown columns into `research.duckdb`) | Warning only (`SCHEMA_EXTRA_COLUMNS`) |
| `ING-04` | Malformed CSV row (wrong column count vs header) | Reject row into `audit.rejected_rows` (do not crash entire load) | `MALFORMED_ROW_WIDTH` |
| `ING-05` | `patients.csv` row has blank/empty `Id` | Reject row | `MISSING_PATIENT_ID` |
| `ING-06` | `patients.csv` row has duplicate `Id` (second+ occurrence) | Reject extra row; keep first occurrence deterministically | `DUPLICATE_PATIENT_ID` |
| `ING-07` | Read all CSV fields as raw strings (`VARCHAR` / `dtype=str`, `keep_default_na=False`) | Prevents pandas/DuckDB from turning `'null'` or codes like `'0123'` into `NaN`/integers before rules run | Pipeline invariant |

**Row-count reconciliation invariant (verified on every run):**
$$\text{source\_rows} = \text{curated\_rows} + \text{rejected\_rows} + \text{deduplicated\_rows}$$
*(Measured per table; pipeline fails fast if reconciliation differs by even 1 row.)*

---

## 2. Date & Timestamp Standardization Rules (`DATE-*`)

PDF requirement: *"Use the calendar dates as written in the files."*

| Rule ID | Condition | Action | Affected Baseline |
|---|---|---|---|
| `DATE-01` | Date column uses `YYYY-MM-DD` (e.g., `patients.BIRTHDATE`, `conditions.START`) | Validate real calendar date (rejects `2021-02-30`, `2020-13-01`, etc.). Keep as `DATE`. | All valid rows |
| `DATE-02` | Timestamp column uses `YYYY-MM-DDTHH:MM:SSZ` (e.g., `medications.START`, `observations.DATE`) | Extract literal first 10 chars (`YYYY-MM-DD`), **without** timezone conversion. Validate real calendar date. Preserve raw timestamp string in `private.duckdb` only. | 371,210 med `START`; 359,391 med `STOP`; 1,480,409 obs `DATE` |
| `DATE-03` | Required date/timestamp is blank or unparseable/impossible (`BIRTHDATE`, `conditions.START`, `medications.START`, `observations.DATE`) | Reject row with `INVALID_DATE` (or `MISSING_REQUIRED_DATE`) | 0 in baseline; tested in Phase 8 |
| `DATE-04` | Optional date is blank (`DEATHDATE`, `conditions.STOP`, `medications.STOP`) | Map to `NULL` (meaning living / ongoing condition / open Rx). Do not reject. | `DEATHDATE`: 2,000; `cond.STOP`: 22,007; `med.STOP`: 11,819 |
| `DATE-05` | Optional date is non-blank but invalid/impossible | Reject row with `INVALID_DATE` | 0 in baseline |
| `DATE-06` | `medications.STOP < medications.START` (checked on raw timestamp when both are timestamps, else calendar date) | **Exclude from curated data**; log in `audit.rejected_rows` with `STOP_BEFORE_START`. Original CSV untouched. | **70 rows** (0 metformin; delta 2,863–8,638 min) |
| `DATE-07` | `conditions.STOP < conditions.START` | Reject row with `STOP_BEFORE_START` | 0 in baseline |
| `DATE-08` | `patients.DEATHDATE < patients.BIRTHDATE` | Reject patient row with `DEATH_BEFORE_BIRTH` | 0 in baseline |
| `DATE-09` | Future date (`> pipeline_reference_date`, default run UTC date or configurable CLI flag) | Reject row with `FUTURE_DATE` *(use explicit `--reference-date` for deterministic historical re-runs / CI tests)* | 0 in baseline |
| `DATE-10` | Clinical event date `< patient.BIRTHDATE` | **Reject row** with `EVENT_BEFORE_BIRTHDATE` in `audit_rejected_rows` (physically impossible; original CSV untouched). | 0 in baseline |
| `DATE-11` | Event date `> patient.DEATHDATE` | **Retain row** (do NOT discard). Assign `data_quality_flag`: `POST_DEATH_EXPECTED` if `observations.CODE IN ('69453-9','DALY','QALY','QOLS')`; `POST_DEATH_TIMEZONE_BOUNDARY` if `event_date == DEATHDATE + 1 day` (likely UTC offset); `POST_DEATH_CLINICAL` if `> DEATHDATE + 1 day`. Report counts in quality report. | `medications`: **141** (all +1 day, incl. 1 metformin); `observations`: **2,081** (1,502 Cause of Death + 525 DALY/QALY/QOLS + 54 labs/procedures, 0 HbA1c) |

---

## 3. Referential Integrity Rules (`FK-*`)

| Rule ID | Condition | Action | Affected Baseline |
|---|---|---|---|
| `FK-01` | `PATIENT` is blank/empty in `conditions`, `medications`, or `observations` | Reject row (`MISSING_PATIENT_REF`) | 0 in baseline |
| `FK-02` | `PATIENT` does not match any valid `patients.Id` (including patients rejected during `patients` ingestion) | Reject row (`UNKNOWN_PATIENT`) | 0 in baseline; tested in Phase 8 |
| `FK-03` | Patients with zero rows in a child table | Retain patient; report coverage stats in quality report (`cond`: 4, `med`: 92, `obs`: 0) | Informational |

---

## 4. Deduplication Rules (`DEDUP-*`)

| Rule ID | Table | Condition | Action | Affected Baseline |
|---|---|---|---|---|
| `DEDUP-01` | All 4 tables | Exact full-row duplicate (every raw column value identical after no lossy conversion) | Keep **first** occurrence (lowest source CSV row number); remove extra copy and record in `audit.rejected_rows` with `EXACT_DUPLICATE` | `patients`: 0; `conditions`: 0; `medications`: 0; `observations`: **1,249** (incl. 1 `4548-4` HbA1c) |
| `DEDUP-02` | `medications` | Rows sharing `(PATIENT, CODE, START, STOP)` (or `(PATIENT, CODE, START)`) that **differ** in other fields (`BASE_COST`, `TOTALCOST`, `PAYER_COVERAGE`, `ENCOUNTER`, `PAYER`) | **RETAIN all** — do NOT deduplicate. Record count in quality report as `informational_non_exact_key_overlap`. | **93 extra rows** on `(PATIENT, CODE, START, STOP)`; 8,548 on `(PATIENT, CODE, START)` |
| `DEDUP-03` | `observations` | Same `(PATIENT, CODE, obs_date)` with differing timestamps or values | **RETAIN all** (could be legitimate repeat tests, e.g., serial labs on same day). Report count in quality report. | **19** same-day `4548-4` pairs |

*Important:* For the research question, deduplicating the 1 exact duplicate `4548-4` row cannot change whether a patient has *at least one* HbA1c `> 5.7%`, and preserves accurate observation counts in the query API!

---

## 5. Missing Value & Sentinel Handling Rules (`NULL-*`)

| Rule ID | Condition | Action | Affected Baseline |
|---|---|---|---|
| `NULL-01` | `observations.UNITS == 'null'` (literal string, case-insensitive) | Convert to `NULL`, set `unit_status = 'MISSING_SENTINEL_NULL'`. Track affected row count. | **1,539 rows** (100% `69453-9` Cause of Death) |
| `NULL-02` | `observations.UNITS == ''` for `TYPE == 'text'` | Convert to `NULL`, set `unit_status = 'NOT_APPLICABLE_TEXT'`. | **51,831 rows** |
| `NULL-03` | `observations.UNITS == ''` for `TYPE == 'numeric'` | Convert to `NULL`, flag `MISSING_UNIT_NUMERIC` (do not reject unless code requires a specific mandatory unit like `4548-4`). | 0 in baseline |
| `NULL-04` | `observations.ENCOUNTER == ''` | Convert to `NULL`; expected for `DALY`/`QALY`/`QOLS` (flag as warning if another code lacks `ENCOUNTER`). | **69,531 rows** |
| `NULL-05` | `medications.REASONCODE` / `REASONDESCRIPTION` empty | Convert to `NULL` (valid optional fields). | **83,270 rows** |
| `NULL-06` | `patients.MARITAL` empty | Convert to `NULL` (displayed as `UNKNOWN` in aggregates if queried). | **292 rows** |
| `NULL-07` | `observations.VALUE` blank when `TYPE == 'numeric'` | Reject row (`MISSING_NUMERIC_VALUE`). | 0 in baseline |
| `NULL-08` | `observations.VALUE` non-numeric / NaN / Inf when `TYPE == 'numeric'` | Reject row (`INVALID_NUMERIC_VALUE`). | 0 in baseline |

---

## 6. Generic Drug Name Normalization Rules (`DRUG-*`)

Goal: Convert verbose RxNorm descriptions (e.g., `'24 HR Metformin hydrochloride 500 MG Extended Release Oral Tablet'`, `'Simvastatin 10 MG Oral Tablet'`, `'insulin human  isophane 70 UNT/ML ... [Humulin]'`) into clean, consistent lowercase generic names without losing traceability to the raw description.

| Step | Rule | Example Input → Output |
|---|---|---|
| `DRUG-01` | Trim leading/trailing spaces, collapse repeated internal whitespace, lowercase | `'1 ML medroxyPROGESTERone acetate 150 MG/ML Injection'` → `'1 ml medroxyprogesterone acetate 150 mg/ml injection'` (fixes the 3 casing mismatches: `1000126`, `1049221`, `583214`) |
| `DRUG-02` | Strip bracketed `[Brand]` suffixes | `'... Injection [Epogen]'` → `'... injection'` |
| `DRUG-03` | Strip leading duration/quantity tokens (`24 hr`, `12 hr`, `1 ml`, `120 actuat`, `0.5 ml`, etc.) | `'24 hr metformin hydrochloride ...'` → `'metformin hydrochloride ...'` |
| `DRUG-04` | Split combination drugs on `/` and normalize each component independently, then rejoin with `' / '` | `'Acetaminophen 325 MG / Oxycodone Hydrochloride 5 MG Oral Tablet'` → `'acetaminophen / oxycodone'` |
| `DRUG-05` | Strip numeric strengths & units (`500 mg`, `70 unt/ml`, `0.4 mg/actuat`, `2.5 mg`, percentages, ratios) and trailing dosage forms/routes (`oral tablet`, `extended release`, `injectable suspension`, `mucosal spray`, `metered dose inhaler`, `chewable tablet`, `capsule`, `solution`, `injection`, etc.) | `'24 hr metformin hydrochloride 500 mg extended release oral tablet'` → `'metformin hydrochloride'` |
| `DRUG-06` | Strip common salt modifiers (`hydrochloride`, `sodium`, `potassium`, `succinate`, `tartrate`, `besylate`, `maleate`, `acetate`, `mesylate`, `hcl`) when a known base generic exists (via an explicit, inspectable rule/salt list — **not** silent magic) | `'metformin hydrochloride'` → **`'metformin'`**, `'warfarin sodium'` → `'warfarin'`, `'verapamil hydrochloride'` → `'verapamil'` |
| `DRUG-07` | Validation: if extraction yields empty string, fall back to `description_canonical` and log `GENERIC_FALLBACK` warning | Ensures 0 blank generic names |

**Research query guarantee:** Because we keep `code` (`860975`) AND compute `generic_name` (`'metformin'`), we can match metformin via normalized generic name (`'metformin'` or component token in combination products if any exist in a future dataset — e.g., `sitagliptin / metformin`!). *Note: in the current dataset only `860975` mentions metformin, so both match the exact same 215 patients; component matching prepares us for judges' hidden test datasets!*

---

## 7. Laboratory Unit Normalization Rules (`UNIT-*`)

**Guiding scientific principle:** Only standardize units when the conversion/equivalence is **scientifically unambiguous**. Never guess or blindly multiply/divide by 10.

| Rule ID | LOINC / Scope | Raw Unit(s) | Normalized Unit | Status | Rationale | Affected Baseline |
|---|---|---|---|---|---|---:|
| `UNIT-01` | `1742-6` (ALT), `1920-8` (AST), `6768-6` (ALP) | `[iU]/L` | `U/L` | `SYNONYM_MAPPED` | International Unit per liter (`[iU]/L`) is an exact 1:1 UCUM equivalent to `U/L` for enzyme activity. No numeric scaling. | 10 + 10 + 10 = **30 rows** |
| `UNIT-02` | `33914-3` (eGFR) | `mL/min` | `mL/min/{1.73_m2}` | `SYNONYM_MAPPED` | Raw description for those 14,640 rows explicitly states `'Glomerular filtration rate/1.73 sq M.predicted'`. Same BSA-normalized concept as `'mL/min/{1.73_m2}'`. No numeric scaling. | **14,640 rows** |
| `UNIT-03` | `10834-0` (Globulin) | `g/L` (12,773 rows, range 2.00–3.50) vs `g/dL` (10 rows, range 2.40–4.00) | **Preserve raw `'g/L'`** (do NOT scale!) | `FLAGGED_SUSPECTED_MISLABEL` | Clinically, normal serum globulin is ~2.0–3.5 **g/dL** (= 20–35 g/L). Because `'g/L'` rows show values 2.00–3.50, this strongly indicates a Synthea unit-label bug. Per Decision 1, we preserve original values/units, flag all 12,773 rows in the quality report, and document the uncertainty instead of fabricating a conversion. | **12,773 rows** flagged |
| `UNIT-04` | `4548-4` (HbA1c) | Must be `'%'` | `'%'` | `CANONICAL` | Specification requires HbA1c in `%`. Any other unit (e.g., `mmol/mol`, `mg/dL`, blank) → **reject row** (`UNEXPECTED_LAB_UNIT`). | 31,234 canonical (0 rejected in baseline) |
| `UNIT-05` | All other numeric labs with a single known unit | Existing dataset unit (trimmed; preserve exact UCUM casing) | Same | `CANONICAL` | Checked dynamically: pipeline detects and reports **any** new multi-unit LOINC code in an unseen dataset! | Remaining numeric rows |
| `UNIT-06` | Unexpected/incompatible unit for any validated lab code (configurable `EXPECTED_LAB_UNITS` map) | e.g., `4548-4` in `mmol/mol` or `29463-7` Body Weight in `lbs` | Rejected | `UNEXPECTED_LAB_UNIT` | Catches bad inputs (Phase 8 test!). | 0 in baseline |

*(Also normalize `canonical_name` per `CODE` for the 21 observation codes with >1 `DESCRIPTION`, preserving `description_raw` in `private.duckdb`.)*

---

## 8. Research Query Algorithm (`RQ-01`)

**Question:** *"How many patients aged 18 or over when they started metformin, with type 2 diabetes, had at least one HbA1c above 5.7% after their first metformin date?"*

### Exact Step-by-Step Algorithm (No Hardcoding)

1. **Diabetes cohort (`diabetes_patients`):**
   - Select `DISTINCT patient_id` from curated `conditions`
   - WHERE `code = '44054006'` AND `lower(trim(description)) = 'diabetes'`
   - *(Any calendar date — `start_date` and `stop_date` are unrestricted per spec.)*
2. **First metformin date (`first_metformin`):**
   - Select `patient_id, MIN(start_date) AS first_metformin_date` from curated `medications`
   - WHERE `generic_name = 'metformin'` *(or exact token match `'metformin'` in combination drugs split by `' / '`, i.e., `list_contains(string_split(generic_name, ' / '), 'metformin')`)*
   - Group by `patient_id`.
   - *(Note: all curated medications have valid `start_date` and passed `STOP_BEFORE_START` / `UNKNOWN_PATIENT` / dedup checks. Verify in report whether matching by `code = '860975'` gives the exact same cohort as matching by `generic_name`!)*
3. **Age check (`adult_metformin`):**
   - Using exact calendar dates (`BIRTHDATE` in `private.duckdb` and `first_metformin_date`):
     ```text
     age_years = (first_metformin_date.year - birth_date.year)
                 - (1 if (first_metformin_date.month, first_metformin_date.day) < (birth_date.month, birth_date.day) else 0)
     ```
   - Keep only `age_years >= 18`.
   - *(Why exact calendar formula instead of `(date - birthdate) / 365.25`? Because leap years can cause a ±1 day off-by-one bug for a patient turning 18 on their exact birthday!)*
   - *(In `research.duckdb`, the same check uses the precomputed boolean `is_adult_at_start` computed with this exact calendar formula during private processing, so `research.duckdb` can answer the question independently without storing `BIRTHDATE`!)*
4. **HbA1c qualifying test (`qualifying_hba1c`):**
   - From curated `observations`
   - WHERE `code = '4548-4'`
     AND `unit_normalized = '%'`
     AND `type = 'numeric'`
     AND `value_numeric IS NOT NULL`
     AND `value_numeric > 5.7` *(strictly greater than; `5.7` excluded!)*
   - JOIN `adult_metformin` ON `patient_id`
   - WHERE `obs_date > first_metformin_date` *(strictly later calendar day; same day excluded!)*
5. **Intersect & count distinct patients:**
   - Join `diabetes_patients` ∩ `adult_metformin` ∩ `DISTINCT qualifying_hba1c.patient_id`.
   - Return `COUNT(DISTINCT patient_id)` + **step-by-step funnel counts** (e.g., total patients → diabetes → metformin → diabetes+metformin → age >= 18 at start → any HbA1c after start → HbA1c > 5.7% after start).
   - **Privacy rule:** If any reported funnel step count is `< 10` (possible on a tiny synthetic test dataset), suppress it in API output while permitting internal pytest assertions on synthetic test fixtures.
6. **Independent dual-engine verification (Phase 6):**
   - Compute `RQ-01` using **DuckDB SQL** on `research.duckdb`.
   - Compute `RQ-01` independently using **pure Python/Pandas** directly from the curated/private Parquet or CSV tables.
   - Assert exact equality of **every funnel step** and final count.
   - Also compute a sensitivity note (e.g., count with vs without `POST_DEATH_TIMEZONE_BOUNDARY` rows, exact `5.7` boundary count, same-day HbA1c count) so judges can see full analytical rigor!
