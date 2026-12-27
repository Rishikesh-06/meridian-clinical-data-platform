# Privacy & De-identification Design

This document details how the platform protects patient identity, verifies zero leakage, assesses residual re-identification risks, and defends against aggregate query attacks.

---

## 1. Threat Model

We assume three potential risk surfaces:
1. **Researcher / API user** querying `clinical_research.duckdb` through the FastAPI service (including adversarial attempts to single out an individual, inject SQL, or combine overlapping aggregate queries).
2. **File/log exposure** (accidental commit of reports, logs, or researcher DB).
3. **Dataset linkage attack** (attempting to join `research.duckdb` against external voter/census/hospital records using dates, geography, rare diagnoses, or exact expenses).

---

## 2. Stable Pseudonymization Strategy (HMAC-SHA256)

### Why HMAC-SHA256 instead of plain SHA-256 or sequential integers?
- **Plain SHA-256 is unsafe** for predictable identifiers like UUIDs (rainbow-table/known-ID confirmation attack: an attacker who knows a patient's original ID can re-hash it and immediately find their row).
- **Sequential integers (`1, 2, 3...`) break stability** when a dataset grows, re-orders, or arrives in a new folder.
- **HMAC-SHA256(secret_key, domain_prefix + normalized_id)** solves both: it is **irreversible without the secret key**, **stable across repeated runs**, and **consistent across all four files** (`patients`, `conditions`, `medications`, `observations`).

### Exact Construction
- **Domain separation** prevents cross-entity token confusion:
  - Patient ID: `PAT_` + full 64 uppercase hex chars (256-bit) of `HMAC-SHA256(key, "PAT:" + lower(trim(raw_id)))`
  - Encounter ID: `ENC_` + full 64 uppercase hex chars (256-bit) of `HMAC-SHA256(key, "ENC:" + lower(trim(raw_encounter)))`
  - Payer ID: `PAY_` + full 64 uppercase hex chars (256-bit) of `HMAC-SHA256(key, "PAY:" + lower(trim(raw_payer)))`
- **Collision safety:** Full 256-bit digests eliminate truncation risk completely. Even so, the pipeline **explicitly asserts** zero collisions (`distinct_raw == distinct_pseudonym`) on every run and aborts if a collision ever occurs!

### Persistent Secret Key Lifecycle
1. **Priority order for loading key:**
   - Environment variable `CDP_HMAC_SECRET` (hex/base64, minimum 32 bytes / 256 bits) — recommended for CI/deployment.
   - Local key file `.secrets/hmac_key` (outside `output/`, **strictly `.gitignore`d**, permissions restricted to current user).
2. **First-run generation:** If neither exists (and user runs CLI locally), generate 32 cryptographically random bytes via `secrets.token_bytes(32)`, save to `.secrets/hmac_key`, and log a safe message *"Generated new persistent local HMAC key (location: .secrets/hmac_key; never commit or share)"* — **never** print the key itself!
3. **Never stored in:** `research.duckdb`, `private_audit.duckdb`, JSON reports, frontend bundle, logs, or GitHub.
4. **Cross-run repeatability:** Running the pipeline twice on the same folder with the same key yields **identical** `PAT_...`, `ENC_...`, and `PAY_...` tokens across all 4 files. Using a *different* key yields completely unlinkable tokens (good for separating environments).

---

## 3. Identifier & Quasi-Identifier Audit (Verified on Phase 1 Dataset)

### A. Direct Identifiers (100% Dropped or Pseudonymized)
- **Dropped completely (never written to `research.duckdb`, `private_audit.duckdb`, reports, logs, or API):**
  `SSN` (note: 7 dup rows in raw), `DRIVERS` (60 dup rows in raw), `PASSPORT`, `PREFIX`, `FIRST`, `LAST`, `SUFFIX`, `MAIDEN`, `ADDRESS`, `LAT`, `LON`.
- **Pseudonymized:** `patients.Id` / `*.PATIENT`, `*.ENCOUNTER`, `medications.PAYER`.

### B. Quasi-Identifiers Evaluated

| Attribute | Risk Found in Dataset | Mitigation |
|---|---|---|
| `BIRTHDATE` | High (exact day + gender + state narrows identity sharply) | **Dropped** from `research.duckdb`. Exact age computed in private layer first (`is_adult_at_start`, `age_band_at_start`, `age_band_at_cutoff`). |
| `DEATHDATE` | High (publicly searchable in obituaries/death indices!) | **Dropped** from `research.duckdb`. Replaced by `is_deceased` boolean. |
| `CITY` | Very high (214/322 cities `< 10`, **56 singletons**) | **Dropped** from `research.duckdb`. |
| `ZIP` | Very high (203/270 ZIPs `< 10`, **31 singletons**) | **Dropped** from `research.duckdb`. |
| `COUNTY` | Medium (1/14 counties has count = **6**) | **Dropped** from `research.duckdb`. |
| `BIRTHPLACE` | High (424 distinct values) | **Dropped** from `research.duckdb`. |
| `STATE` | Very low here (100% Massachusetts) | Retained; API still enforces `k >= 10` for any dataset. |
| `RACE` | Medium (`native`=**9**, `other`=**3**) | Grouped into `other_or_native` (n=**12**) in `research.duckdb`. |
| `HEALTHCARE_EXPENSES` | Very high (**all 3,539 values unique!**) | Exact float **dropped**; replaced by coarse `expense_band`. |
| `HEALTHCARE_COVERAGE` | High (3,386 distinct floats) | Exact float **dropped**; replaced by coarse `coverage_band`. |
| Rare diagnoses | **19 / 152** conditions `< 10` patients (e.g. `427089005` = 1, `157141000119108` = 1, `60951000119105` = 1) | Hidden from `/catalog/options`; any query returning `< 10` refused/suppressed. |
| Rare medications | **46 / 161** medication codes `< 10` patients | Hidden from `/catalog/options`; any query returning `< 10` refused/suppressed. |
| Event dates (`start_date`, `obs_date`) | Medium-high in longitudinal sequences (e.g., exact date of rare procedure or prescription) | Never returned as row-level data by the API. Optional **Date Shifting** bonus shifts every patient's dates consistently across all 4 tables, breaking calendar-date linkage with external records while keeping exact clinical intervals & RQ-01 identical! |

### C. Combination Re-identification Risk (Honest Assessment)
Even after dropping direct PII and rare geography, **combinations** inside `research.duckdb` remain dangerous if a user ever gained direct SQL access to the file:
- `gender` + `age_band_at_cutoff` + `race_group` + `ethnicity` + `marital` + longitudinal event dates + `medications.total_cost` (exact float!) can uniquely isolate a patient.
- Therefore, **`research.duckdb` is treated as a controlled analytical backend, NOT an open public download**, and the API only allows single-dimension grouped aggregates with `k >= 10`.

---

## 4. Cumulative & Overlapping Query Attack Analysis (Required Written Explanation)

The PDF asks: *"Refuse counts under 10, and explain in writing how you would handle several queries that together reveal one person. You don't need to code that part."*

### How Repeated / Overlapping Queries Break `k >= 10`

1. **Differencing Attack:**
   - Query A: "Patients with Diabetes (`44054006`) aged 40–49" → returns `50`.
   - Query B: "Patients with Diabetes (`44054006`) aged 40–49 **AND** NOT taking drug X" → returns `49`.
   - Subtraction reveals **1 exact patient** (`50 - 49 = 1`) takes drug X, even though neither query returned a count `< 10`!
2. **Intersection / Filter Narrowing Attack:**
   - Combining multiple legitimate filters (diagnosis + drug + exact lab threshold `HbA1c > 7.8`, then `HbA1c > 7.9`) lets an attacker binary-search an individual's exact lab value (`count(HbA1c > 7.8) = 15`, `count(HbA1c > 7.9) = 14` → one person has HbA1c in `(7.8, 7.9]`).
3. **Complementary Suppression Attack (in `group_by` queries):**
   - Total patients = `100`. Group by `race_group`: `white = 80`, `black = 12`, `other = <suppressed>`.
   - Attacker computes `100 - 80 - 12 = 8` directly!
4. **Zero-vs-Suppressed Side Channel:**
   - If `count == 0` returns `"0"` while `1 <= count <= 9` returns `"REFUSED (< 10)"`, an attacker learns whether **at least one** matching patient exists in the cohort!
5. **Membership / Reconstruction Attacks (Dinur–Nissim):**
   - Asking $O(n)$ random overlapping aggregate queries lets an attacker mathematically reconstruct a large fraction of the underlying binary database even with small amounts of noise.

### Recommended Controls for a Production Clinical Platform

1. **Differential Privacy (DP) with Privacy Budget Accounting:**
   - Add calibrated Laplace or Gaussian noise to every aggregate count ($\varepsilon$-DP), and enforce a **cumulative per-user / per-project privacy budget** ($\varepsilon_{\text{total}}$) that halts further queries once exhausted.
   - *Trade-off:* Slight statistical inaccuracy on counts; requires careful tuning for small cohorts.
2. **Complementary (Secondary) Suppression:**
   - Whenever one group cell is `< 10`, suppress at least one additional cell (typically the next smallest) so totals cannot recover the hidden value by subtraction.
3. **Uniform Suppression on `count < 10` (incl. `0`):**
   - Treat `0` identically to `1..9` for sensitive filter queries so attackers cannot distinguish "no matching patients" from "1–9 matching patients." *(We implement this clean safeguard in Phase 7!)*
4. **Threshold Quantization / Pre-defined Bins:**
   - Instead of accepting arbitrary float thresholds like `5.713`, snap or restrict lab queries to clinically meaningful bands (e.g., `5.7`, `6.5`, `7.0`, `8.0`, `9.0`) to block binary-search attacks on exact values.
5. **Query Audit Logging & Rate Limiting:**
   - Log every API query shape, authenticated user/session, timestamp, and returned bucket hash to detect systematic differencing or rapid threshold sweeps. Rate-limit and lock suspicious sessions.
6. **Minimum Set-Difference / Cohort-Tracking Check:**
   - In high-sensitivity research enclaves, track recent query predicate sets per user and reject queries whose cohort overlaps >95% (or differs by `< 10` patients) with an earlier query (e.g., Diffix-style sticky noise + query-set overlap checks).
7. **Authentication, RBAC & Data Use Agreements:**
   - Real deployments pair technical controls with legal governance: verified researcher identity, IRB approval, and terms prohibiting re-identification attempts.

---

## 5. Honest Limitations of Pseudonymization

- **Pseudonymization is NOT anonymization.** Under frameworks like GDPR, HMAC-pseudonymized data remains **personal/pseudonymous data** as long as the secret key exists or indirect linkage is possible.
- **Insider / key-theft risk:** Anyone holding both `dataset/` and `.secrets/hmac_key` can re-link every pseudonym instantly.
- **Longitudinal uniqueness:** Clinical trajectories (rare drug + diagnosis + lab sequence + dates) often uniquely identify individuals even without names — which is why API suppression + optional date shifting + access control are mandatory layers.
- **No differential privacy noise yet:** While `k >= 10` and suppression reduce obvious small-cell leaks, exact counts `>= 10` are still mathematically vulnerable to differencing attacks by a determined adversary.
- **Synthetic dataset context:** Although the Coherent Data Set is 100% synthetic (MITRE, CC BY 4.0), our platform treats every record strictly as real protected health information (PHI).
- **No exact medication cost columns:** Exact `base_cost`, `payer_coverage`, and `total_cost` are excluded from `research.duckdb`, the API, and the frontend (not needed for the research question; prevents cost-based fingerprinting).

---

## 6. Automated Privacy Verification (Leak Scanner)

On every pipeline run, `src/privacy/leak_scanner.py` scans:
- All tables and columns in `output/research/clinical_research.duckdb`
- All JSON files in `output/reports/`
- All log files in `output/logs/`

It verifies **0 hits** for:
- Forbidden column names (`SSN`, `DRIVERS`, `PASSPORT`, `FIRST`, `LAST`, `MAIDEN`, `ADDRESS`, `CITY`, `ZIP`, `COUNTY`, `LAT`, `LON`, `BIRTHPLACE`, `BIRTHDATE`, `DEATHDATE`).
- Sampled raw patient IDs, SSNs, driver's license numbers, passport numbers, and full names (checked purely in memory — **never printed** even if a leak were found; only the *field name and hit count* would be logged!).
- Regex patterns matching SSNs (`\d{3}-\d{2}-\d{4}`) and UUID-shaped unpseudonymized patient IDs inside researcher-facing outputs.
- Any occurrence of the HMAC secret key string.

---

## 7. Optional Bonus Design: Per-Patient Date Shifting

When invoked with `--date-shift`:
- Compute a deterministic integer day offset per patient using the secret HMAC key:
  $$\text{offset\_days} = \left(\text{int}(\text{HMAC-SHA256}(k, \text{"SHIFT:"} + \text{raw\_id})[:8], 16) \bmod 365\right) - 182$$
  *(range: `[-182, +182]` days — about ±6 months, unique per patient, stable across runs, never stored in `research.duckdb`).*
- Apply the **exact same offset** to every date belonging to that patient across all four tables (`BIRTHDATE`, `DEATHDATE`, `conditions.START/STOP`, `medications.START/STOP`, `observations.DATE`).
- Because age (`(date + d) - (birth + d)`) and ordering (`(obs + d) > (met + d)`) are invariant under translation, **the RQ-01 answer MUST remain 100% identical** — verified automatically in a dedicated test!
- *Security note:* In unshifted mode vs shifted mode, the offset `d` shifts calendar-seasonality slightly; note that real-world events like holiday spikes or guideline-change dates require careful design if seasonality matters.
