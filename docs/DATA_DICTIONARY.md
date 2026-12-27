# Data Dictionary — Mini Clinical Data Platform

This document describes **every column** across all four source CSV files observed in `dataset/` during Phase 1 inspection (52 columns total). No values from patient records appear here—only schemas, counts, medical codes, and rule definitions.

> **Source of truth:** Dumroo.ai Hackathon 2026 Problem 3 PDF + Phase 1 read-only inspection of `patients.csv` (3,539 rows), `conditions.csv` (35,874 rows), `medications.csv` (371,210 rows), and `observations.csv` (1,480,409 rows).

## Disposition & Privacy Classification Legend

| Privacy Class | Meaning |
|---|---|
| **Direct Identifier** | Uniquely identifies a person directly (name, SSN, passport, street address, coordinates, raw patient ID). **Must never appear** in researcher-facing outputs or logs. |
| **Linkable System ID** | UUID linking encounters or payers. Could correlate records across external datasets or enable re-identification if leaked. |
| **Quasi-Identifier (QI)** | Not identifying alone, but dangerous when combined (birth/death dates, ZIP, city, county, race, gender, exact healthcare expenses). |
| **Clinical Data** | Non-identifying medical codes, descriptions, values, units, and flags (still sensitive when paired with a patient). |

| Disposition | Meaning |
|---|---|
| **Drop** | Removed completely before entering the researcher-facing database (`research.duckdb`). Kept only in ephemeral raw staging/private processing where required (e.g., to compute age). |
| **Pseudonymize** | Replaced deterministically with an HMAC-SHA256 token (`PAT_...`, `ENC_...`, `PAY_...`) using a persistent secret key stored outside `research.duckdb`. |
| **Transform** | Derived, standardized, or generalized before reaching `research.duckdb` (e.g., `YYYY-MM-DD` dates, generic drug name, `age_band`, suppressed rare race). |
| **Retain** | Kept as-is (after trimming/type-casting and validation). |
| **Retain + Flag** | Kept unchanged in value, paired with an audit/quality flag column when anomalies exist. |

---

## 1. `patients.csv` (3,539 rows, 25 columns)

| # | Source Column | Meaning | Raw / Target Type | Missing Count & Behavior | Privacy Class | Disposition | Normalization Rules | Validation Rules |
|---:|---|---|---|---:|---|---|---|---|
| 1 | `Id` | Unique synthetic patient UUID (primary key) | String / `VARCHAR` | 0 empty. Blank/duplicate `Id` → reject row. | Direct Identifier | **Pseudonymize** → `patient_id` (`PAT_<hex>`) | Trim whitespace; compute `HMAC-SHA256(key, "PAT:" + lower(trim(Id)))` truncated to 16 hex chars (64 bits; see §4 collision check). | Must be non-empty and unique within `patients.csv`. |
| 2 | `BIRTHDATE` | Patient date of birth (`YYYY-MM-DD`) | String → `DATE` | 0 empty. Blank/unparseable → reject row. | Quasi-Identifier (high) | **Transform & Drop raw** (private keeps `DATE`; researcher drops raw, stores `birth_decade` / `age_band_at_cutoff` or `age_band`) | Parse literal calendar date `YYYY-MM-DD` (no timezone conversion). Compute exact integer age on event dates in private layer before dropping raw `BIRTHDATE`. | Valid calendar date; not in future (> run reference date); `BIRTHDATE <= DEATHDATE` if death present. |
| 3 | `DEATHDATE` | Patient date of death (`YYYY-MM-DD`) | String → `DATE` (nullable) | 2,000 empty → living/unknown death status (`NULL`). | Quasi-Identifier (high) | **Transform & Drop raw** → `is_deceased` (`BOOLEAN`) in `research.duckdb` | Parse literal `YYYY-MM-DD`; derive `is_deceased = (DEATHDATE IS NOT NULL)`. Keep raw `DEATHDATE` only in `private.duckdb` to flag post-death events. | If present: valid date, not in future, `>= BIRTHDATE`. |
| 4 | `SSN` | Social Security Number | String | 0 empty. Note: 7 duplicate rows exist (3,532 unique / 3,539). | Direct Identifier | **Drop** | Never copied beyond raw staging. Do NOT use as identity key. | Count non-empty & collision stats in quality report only (never print values). |
| 5 | `DRIVERS` | Driver's license number | String | 55 empty. Note: 60 duplicate rows exist (3,424 unique / 3,484 non-empty). | Direct Identifier | **Drop** | Never copied beyond raw staging. Do NOT use as identity key. | Count non-empty & collision stats in quality report only. |
| 6 | `PASSPORT` | Passport number | String | 104 empty (3,435 unique). | Direct Identifier | **Drop** | Never copied beyond raw staging. | None beyond schema presence check. |
| 7 | `PREFIX` | Name prefix (`Mr.`, `Mrs.`, etc.) | String | 60 empty. | Direct Identifier | **Drop** | Never copied beyond raw staging. | None beyond schema presence check. |
| 8 | `FIRST` | First name | String | 0 empty. | Direct Identifier | **Drop** | Never copied beyond raw staging. | None beyond schema presence check. |
| 9 | `LAST` | Last name | String | 0 empty. | Direct Identifier | **Drop** | Never copied beyond raw staging. | None beyond schema presence check. |
| 10 | `SUFFIX` | Name suffix | String | 3,477 empty. | Direct Identifier | **Drop** | Never copied beyond raw staging. | None beyond schema presence check. |
| 11 | `MAIDEN` | Maiden name | String | 2,424 empty. | Direct Identifier | **Drop** | Never copied beyond raw staging. | None beyond schema presence check. |
| 12 | `MARITAL` | Marital status (`M`, `S`) | String → `VARCHAR` (nullable) | 292 empty → store as `NULL` / `'UNKNOWN'` in aggregates. | Quasi-Identifier (low-med) | **Retain** (trim + uppercase) | Trim & uppercase; empty → `NULL`. | Allowed domain `{M, S, D, W, NULL}` (warn on unexpected codes). |
| 13 | `RACE` | Self-reported race | String → `VARCHAR` | 0 empty (`white`=2,978, `black`=316, `asian`=233, `native`=9, `other`=3). | Quasi-Identifier (med; rare cells `< 10`!) | **Transform** → `race_group` (combine `native` + `other` → `'other_or_native'`, n=12) | Trim & lowercase; map categories with cohort count `< 10` into `'other_or_native'` in `research.duckdb` (keep raw aggregate distribution note only in private report if `>= 10` or flagged as suppressed). | Non-empty string; log any new unseen categories. |
| 14 | `ETHNICITY` | Ethnicity (`nonhispanic`, `hispanic`) | String → `VARCHAR` | 0 empty (`nonhispanic`=3,202, `hispanic`=337). | Quasi-Identifier (low-med) | **Retain** (trim + lowercase) | Trim & lowercase. | Allowed domain / warn on unseen values. |
| 15 | `GENDER` | Sex / gender (`M`, `F`) | String → `VARCHAR` | 0 empty (`M`=1,978, `F`=1,561). | Quasi-Identifier (low) | **Retain** (trim + uppercase) | Trim & uppercase. | Allowed domain `{M, F, U, O}` (warn on unseen values). |
| 16 | `BIRTHPLACE` | City/state/country of birth | String | 0 empty (424 distinct values). | Quasi-Identifier (high) | **Drop** | Dropped completely from `research.duckdb` (high uniqueness when combined with age/race). | None beyond schema check. |
| 17 | `ADDRESS` | Street address | String | 0 empty (3,539 unique — 1 per patient). | Direct Identifier | **Drop** | Never copied beyond raw staging. | None beyond schema check. |
| 18 | `CITY` | Residential city | String | 0 empty (322 distinct; 214 `< 10`, 56 singletons). | Quasi-Identifier (very high) | **Drop** | Dropped from `research.duckdb` due to 214 small cells. | None beyond schema check. |
| 19 | `STATE` | Residential state | String → `VARCHAR` | 0 empty (100% `Massachusetts`). | Quasi-Identifier (very low here) | **Retain** (trim) | Trim whitespace. Note: if a future dataset has states with `< 10` patients, API `k >= 10` suppression still blocks small cells. | Non-empty string. |
| 20 | `COUNTY` | Residential county | String | 0 empty (14 distinct; 1 county count = 6). | Quasi-Identifier (med; `< 10` cell) | **Drop** | Dropped from `research.duckdb` to eliminate known count-6 cell. | None beyond schema check. |
| 21 | `ZIP` | Postal code | String | 1,660 empty (270 distinct; 203 `< 10`, 31 singletons). | Quasi-Identifier (very high) | **Drop** | Dropped from `research.duckdb` due to 203 small cells and missingness. | None beyond schema check. |
| 22 | `LAT` | Latitude coordinate | String → float | 0 empty (3,539 unique — exact home location). | Direct Identifier | **Drop** | Never copied beyond raw staging. | None beyond schema check. |
| 23 | `LON` | Longitude coordinate | String → float | 0 empty (3,539 unique — exact home location). | Direct Identifier | **Drop** | Never copied beyond raw staging. | None beyond schema check. |
| 24 | `HEALTHCARE_EXPENSES` | Lifetime healthcare expenses | String → float | 0 empty (min 1,653.23, max 2,188,570.01; **3,539 unique!**). | Quasi-Identifier (very high — unique fingerprint!) | **Transform** → `expense_band` (coarse bucket, e.g., `<10k`, `10k-50k`, `50k-250k`, `250k-1M`, `1M+`) | Parse numeric; bucket raw value into broad bands; drop exact float from `research.duckdb` so it cannot fingerprint patients. | Must parse as finite float `>= 0`; else reject/flag. |
| 25 | `HEALTHCARE_COVERAGE` | Lifetime payer coverage | String → float | 0 empty (min 0.0, max 567,354.92; 3,386 unique). | Quasi-Identifier (high) | **Transform** → `coverage_band` (coarse bucket, e.g., `0`, `<10k`, `10k-50k`, `50k-250k`, `250k+`) | Parse numeric; bucket raw value into broad bands; drop exact float from `research.duckdb`. | Must parse as finite float `>= 0`; else reject/flag. |

---

## 2. `conditions.csv` (35,874 rows, 6 columns)

| # | Source Column | Meaning | Raw / Target Type | Missing Count & Behavior | Privacy Class | Disposition | Normalization Rules | Validation Rules |
|---:|---|---|---|---:|---|---|---|---|
| 1 | `START` | Condition onset date (`YYYY-MM-DD`) | String → `DATE` | 0 empty. Blank/invalid → reject (`INVALID_DATE`). | Quasi-Identifier (med when exact) | **Transform** → `start_date` (`DATE`, optionally date-shifted in bonus mode) | Trim; take literal `YYYY-MM-DD` calendar date (no TZ shift). | Valid calendar date; not in future; `>= BIRTHDATE` (flag if `< BIRTHDATE`); flag `after_death_flag` if `> DEATHDATE`. |
| 2 | `STOP` | Condition resolution date (`YYYY-MM-DD`) | String → `DATE` (nullable) | 22,007 empty → ongoing/chronic condition (`NULL`). Do not reject. | Quasi-Identifier (med when exact) | **Transform** → `stop_date` (`DATE`, nullable) | Empty → `NULL`; else literal `YYYY-MM-DD`. | If present: valid date; if `STOP < START` → reject (`STOP_BEFORE_START`). |
| 3 | `PATIENT` | Foreign key → `patients.Id` | String → `VARCHAR` | 0 empty. Blank or unmatched → reject (`UNKNOWN_PATIENT`). | Direct Identifier | **Pseudonymize** → `patient_id` (`PAT_<hex>`) | Same HMAC-SHA256 rule as `patients.Id`. | Must exist in ingested valid `patients.Id` set. |
| 4 | `ENCOUNTER` | Encounter UUID | String → `VARCHAR` | 0 empty. | Linkable System ID | **Pseudonymize** → `encounter_id` (`ENC_<hex>`) | `HMAC-SHA256(key, "ENC:" + lower(trim(ENCOUNTER)))` truncated to 16 hex chars. | Non-empty string (warn if blank). |
| 5 | `CODE` | SNOMED CT diagnosis code | String → `VARCHAR` | 0 empty (152 distinct; 1:1 with `DESCRIPTION`). | Clinical Data | **Retain** (trim) | Trim whitespace; keep as string (never cast to integer, to preserve leading zeros in future datasets). | Non-empty string; log count of patients (`19` codes have `< 10` patients — suppressed at query time). |
| 6 | `DESCRIPTION` | SNOMED CT diagnosis name | String → `VARCHAR` | 0 empty (152 distinct; `44054006` = `'Diabetes'`). | Clinical Data | **Retain** (trim + collapse internal whitespace) | Trim & normalize spaces (preserve case for readability; store `description_key = lower(trim(...))` if needed for case-insensitive matching). | Non-empty string. |

---

## 3. `medications.csv` (371,210 rows, 13 columns)

| # | Source Column | Meaning | Raw / Target Type | Missing Count & Behavior | Privacy Class | Disposition | Normalization Rules | Validation Rules |
|---:|---|---|---|---:|---|---|---|---|
| 1 | `START` | Prescription start timestamp (`YYYY-MM-DDTHH:MM:SSZ`) | String → `DATE` | 0 empty. Blank/invalid → reject (`INVALID_DATE`). | Quasi-Identifier (med when exact) | **Transform** → `start_date` (`DATE`) | Extract literal calendar date prefix `YYYY-MM-DD` (PDF rule: *"Use the calendar dates as written in the files"*). Retain `start_raw_ts` in `private.duckdb` only. | Valid calendar date; not in future; flag `POST_DEATH_TIMEZONE_BOUNDARY` if `== DEATHDATE + 1 day` (141 rows, incl. 1 metformin) or `POST_DEATH_CLINICAL` if `> DEATHDATE + 1 day`. Do **not** discard. |
| 2 | `STOP` | Prescription stop timestamp (`YYYY-MM-DDTHH:MM:SSZ`) | String → `DATE` (nullable) | 11,819 empty (215 in metformin) → ongoing/open prescription (`NULL`). | Quasi-Identifier (med when exact) | **Transform** → `stop_date` (`DATE`, nullable) | Empty → `NULL`; else literal `YYYY-MM-DD` prefix. Retain `stop_raw_ts` in `private.duckdb` only. | If present: valid date; **if `STOP < START` (raw timestamp or date) → reject (`STOP_BEFORE_START`)** — excludes 70 rows in current dataset. Note: `STOP == START` (42,422 rows) is valid (single-day Rx). |
| 3 | `PATIENT` | Foreign key → `patients.Id` | String → `VARCHAR` | 0 empty. | Direct Identifier | **Pseudonymize** → `patient_id` (`PAT_<hex>`) | Same HMAC-SHA256 rule as `patients.Id`. | Must exist in valid `patients.Id` set; else reject (`UNKNOWN_PATIENT`). |
| 4 | `PAYER` | Insurance payer UUID | String → `VARCHAR` | 0 empty (10 distinct). | Linkable System ID | **Pseudonymize** → `payer_id` (`PAY_<hex>`) | `HMAC-SHA256(key, "PAY:" + lower(trim(PAYER)))` truncated to 16 hex chars. | Non-empty string (warn if blank). |
| 5 | `ENCOUNTER` | Encounter UUID | String → `VARCHAR` | 0 empty (176,936 distinct). | Linkable System ID | **Pseudonymize** → `encounter_id` (`ENC_<hex>`) | Same HMAC-SHA256 `ENC:` rule as `conditions.ENCOUNTER`. | Non-empty string (warn if blank). |
| 6 | `CODE` | RxNorm medication code | String → `VARCHAR` | 0 empty (161 distinct; metformin = `860975`). | Clinical Data | **Retain** (trim) | Trim whitespace; store as `VARCHAR`. | Non-empty string (46 codes have `< 10` patients — suppressed at query time). |
| 7 | `DESCRIPTION` | RxNorm drug name with dosage/form/brand | String → `VARCHAR` | 0 empty (164 raw; 161 trimmed+lowercased; 3 casing diffs). | Clinical Data | **Transform** → keep `description_normalized` + add `generic_name` | 1) Trim, collapse double spaces, lowercase canonical label (`description_canonical`). 2) Extract `generic_name` by stripping `[Brand]` brackets, numeric strengths/units (`500 mg`, `70 unt/ml`, `0.4 mg/actuat`, `24 hr`, `1 ml`, `120 actuat`), and dosage forms (`oral tablet`, `extended release`, `injectable suspension`, etc.) + canonicalizing salts/combinations deterministically (e.g., `'24 HR Metformin hydrochloride 500 MG Extended Release Oral Tablet'` → `'metformin'`). Keep raw `description_raw` in `private.duckdb`. | Non-empty; validate generic-name extractor against all 161 RxNorm codes with zero empty outputs. |
| 8 | `BASE_COST` | Per-dispense base cost | String → `DOUBLE` | 0 empty (0.01–7,019.34). | Clinical / Financial | **Retain** (or aggregate-only in API) | Cast to `DOUBLE`. | Must parse as finite float `>= 0`; else reject/flag (`INVALID_NUMERIC`). |
| 9 | `PAYER_COVERAGE` | Amount paid by payer | String → `DOUBLE` | 0 empty (0.0–6,976.64; 257,049 zeros). | Clinical / Financial | **Retain** | Cast to `DOUBLE`. Zero is valid (uninsured / out-of-pocket). | Must parse as finite float `>= 0`. |
| 10 | `DISPENSES` | Number of dispenses | String → `INTEGER` | 0 empty (1–29,064). | Clinical / Financial | **Retain** | Cast to `INTEGER`. | Must be integer `>= 1`. |
| 11 | `TOTALCOST` | Total prescription cost | String → `DOUBLE` | 0 empty (0.01–2,950,236.45). | Clinical / Financial | **Retain** | Cast to `DOUBLE`. | Must parse as finite float `>= 0`. (Flag if wildly inconsistent with `BASE_COST * DISPENSES`.) |
| 12 | `REASONCODE` | SNOMED indication code | String → `VARCHAR` (nullable) | 83,270 empty → `NULL` (valid; not all prescriptions record a reason). | Clinical Data | **Retain** (trim; empty → `NULL`) | Empty → `NULL`; else trim. | Optional; no rejection when blank. |
| 13 | `REASONDESCRIPTION` | Indication description | String → `VARCHAR` (nullable) | 83,270 empty → `NULL`. | Clinical Data | **Retain** (trim; empty → `NULL`) | Empty → `NULL`; else trim + collapse whitespace. | Optional; no rejection when blank. |

---

## 4. `observations.csv` (1,480,409 rows, 8 columns)

| # | Source Column | Meaning | Raw / Target Type | Missing Count & Behavior | Privacy Class | Disposition | Normalization Rules | Validation Rules |
|---:|---|---|---|---:|---|---|---|---|
| 1 | `DATE` | Observation timestamp (`YYYY-MM-DDTHH:MM:SSZ`) | String → `DATE` | 0 empty. Blank/invalid → reject (`INVALID_DATE`). | Quasi-Identifier (med when exact) | **Transform** → `obs_date` (`DATE`) | Extract literal calendar date prefix `YYYY-MM-DD` (no TZ conversion). Keep `obs_raw_ts` in `private.duckdb` only. | Valid calendar date; not in future; flag `POST_DEATH_EXPECTED` for `69453-9`/`DALY`/`QALY`/`QOLS` (2,027 rows) and `POST_DEATH_CLINICAL` for other post-death rows (54 rows). Do **not** discard. |
| 2 | `PATIENT` | Foreign key → `patients.Id` | String → `VARCHAR` | 0 empty. | Direct Identifier | **Pseudonymize** → `patient_id` (`PAT_<hex>`) | Same HMAC-SHA256 rule as `patients.Id`. | Must exist in valid `patients.Id` set; else reject (`UNKNOWN_PATIENT`). |
| 3 | `ENCOUNTER` | Encounter UUID | String → `VARCHAR` (nullable) | 69,531 empty (100% `DALY`, `QALY`, `QOLS`). Valid → `NULL`. | Linkable System ID | **Pseudonymize** → `encounter_id` (`ENC_<hex>`, nullable) | Empty → `NULL`; else same HMAC-SHA256 `ENC:` rule. | Optional when `CODE IN ('DALY','QALY','QOLS')`; warn if blank for other codes. |
| 4 | `CODE` | LOINC / synthetic observation code | String → `VARCHAR` | 0 empty (155 distinct; HbA1c = `4548-4`). | Clinical Data | **Retain** (trim) | Trim whitespace; store as `VARCHAR`. | Non-empty string. |
| 5 | `DESCRIPTION` | Measurement description | String → `VARCHAR` | 0 empty (21 codes have >1 description variant). | Clinical Data | **Retain** (`description_raw` in private) + add `canonical_name` | Trim + collapse spaces; assign one deterministic `canonical_name` per `CODE` (most frequent standardized label, or curated map for key labs like `4548-4` → `'Hemoglobin A1c'`). | Non-empty string. |
| 6 | `VALUE` | Measured result (numeric or text) | String → `value_text` (`VARCHAR`) + `value_numeric` (`DOUBLE`, nullable) | 0 empty. | Clinical Data | **Transform** (split typed value safely) | If `TYPE == 'numeric'`: parse finite float into `value_numeric` (keep `value_text = trim(VALUE)`). If `TYPE == 'text'`: keep `value_text`, set `value_numeric = NULL`. | If `TYPE == 'numeric'` and `VALUE` fails float parse (or NaN/Inf) → reject (`INVALID_NUMERIC_VALUE`). Note: HbA1c `4548-4` has 0 blanks/non-numeric, range 2.3–9.6. |
| 7 | `UNITS` | Measurement unit string | String → `unit_raw` (`VARCHAR`, nullable) + `unit_normalized` (`VARCHAR`, nullable) + `unit_status` | 51,831 empty (100% `TYPE='text'`); **1,539 literal `'null'`** (`69453-9` Cause of Death). | Clinical Data | **Retain + Transform + Flag** | 1) Empty → `NULL` (`unit_status='NOT_APPLICABLE_TEXT'` if text). 2) Literal `'null'` → `NULL` (`MISSING_SENTINEL_NULL`). 3) Scientifically equivalent 1:1 synonyms ONLY: `[iU]/L` → `U/L` (ALT `1742-6`, AST `1920-8`, ALP `6768-6`); `mL/min` → `mL/min/{1.73_m2}` (eGFR `33914-3`, where description states `/1.73 sq M.predicted`). 4) **Globulin `10834-0` `g/L` (12,773 rows):** preserve `unit_raw='g/L'`, `unit_normalized='g/L'` (DO NOT multiply/divide by 10!), set `unit_status='FLAGGED_SUSPECTED_MISLABEL'`. | If an observation arrives for a known numeric lab with an **unrecognized or incompatible unit** (e.g., `4548-4` in `mmol/mol` or `mg/dL` instead of `%`) → reject (`UNEXPECTED_LAB_UNIT`). Exact `10834-0` `g/L` exception is flagged, not silently converted. |
| 8 | `TYPE` | Value type indicator (`numeric`, `text`) | String → `VARCHAR` | 0 empty (`numeric`=1,372,101; `text`=108,308; 0 mixed per code). | Clinical Data | **Retain** (trim + lowercase) | Trim & lowercase. | Must be in `{'numeric', 'text'}`; else reject (`INVALID_OBS_TYPE`). |

---

## 5. Derived Columns in `research.duckdb`

| Table | Derived Column | Type | Source / Meaning | Privacy Note |
|---|---|---|---|---|
| `patients` | `patient_id` | `VARCHAR` | `PAT_<16-hex>` HMAC-SHA256 | Stable pseudonym; irreversible without secret key. |
| `patients` | `age_band_at_cutoff` | `VARCHAR` | Computed from `BIRTHDATE` vs dataset cutoff date (max event date in dataset or run date, documented) into `0-17`, `18-29`, `30-39`, `40-49`, `50-59`, `60-69`, `70-79`, `80+` | Avoids exposing exact `BIRTHDATE`. |
| `patients` | `is_deceased` | `BOOLEAN` | `DEATHDATE IS NOT NULL` | Avoids exposing exact `DEATHDATE`. |
| `patients` | `race_group` | `VARCHAR` | Rare races (`native`=9, `other`=3) grouped into `other_or_native` (n=12) | Prevents direct `< 10` race cells. |
| `patients` | `expense_band` / `coverage_band` | `VARCHAR` | Coarse buckets replacing unique exact floats | Eliminates exact-float fingerprinting. |
| `medications` | `generic_name` | `VARCHAR` | Normalized generic active ingredient(s) | Enables generic drug queries (e.g., `metformin`). |
| `medications` | `is_adult_at_start` | `BOOLEAN` | Computed in private layer using exact calendar `BIRTHDATE` and `START` date (`age >= 18`) | Allows exact research query in `research.duckdb` **without storing `BIRTHDATE`**. |
| `medications` | `age_band_at_start` | `VARCHAR` | Broad age bracket on prescription `START` date | Supports aggregate age-stratified queries without leaking exact birth date. |
| `medications` | `data_quality_flag` | `VARCHAR` | e.g., `NONE`, `POST_DEATH_TIMEZONE_BOUNDARY`, `POST_DEATH_CLINICAL` | Retains & flags suspicious post-death rows transparently. |
| `observations` | `unit_raw`, `unit_normalized`, `unit_status` | `VARCHAR` | Original unit preserved alongside normalized unit and status | Full traceability; preserves Globulin `10834-0` uncertainty. |
| `observations` | `data_quality_flag` | `VARCHAR` | e.g., `NONE`, `POST_DEATH_EXPECTED`, `POST_DEATH_CLINICAL`, `POTENTIAL_MISLABELED_UNIT` | Transparent quality flags. |
