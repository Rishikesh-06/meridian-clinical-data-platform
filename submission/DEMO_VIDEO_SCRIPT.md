# Meridian — Demo Video Script (Target: ~3m 40s)

**Format:** Asynchronous walkthrough for hackathon judges.  
**Tone:** Calm, technical, credible, concise.

---

### 0:00 – 0:20 | Product Introduction
- **Screen:** `Overview` tab (full desktop `1920×1080`).
- **Voiceover:** *"Hi, I'm presenting **Meridian**, a privacy-by-design clinical research platform built over 1.89 million synthetic EHR records from the Coherent Data Set. Raw clinical extracts are messy, unit-ambiguous, and identifying. Meridian turns them into a reproducible, disclosure-protected research platform — and answers our primary cohort question with **66 distinct eligible patients**."*

### 0:20 – 0:55 | End-to-End Architecture
- **Screen:** Slowly scroll `Overview` to show the row-reconciliation stacked bar chart and Assurance Posture panel; briefly open `Methodology`.
- **Voiceover:** *"Meridian processes four read-only CSVs — patients, conditions, medications, and observations — through five isolated stages: schema validation, clinical normalization, HMAC-SHA256 pseudonymization into physically split DuckDB databases, independent DuckDB and Pandas analytics verification, and a read-only aggregate FastAPI service feeding this React interface. Every single source row is accounted for — zero silent drops."*

### 0:55 – 1:35 | Data Engineering & Integrity
- **Screen:** `Data Quality` tab — pause on the **Globulin `10834-0`** card, the unit status chart, and the Rule Impact table.
- **Voiceover:** *"On the Data Quality page, you can inspect 70 rejected `STOP_BEFORE_START` medication rows and 1,249 exact duplicate observations removed deterministically. Notice our Globulin `10834-0` anomaly card: 12,773 rows labeled `g/L` actually fall in the 2.0–3.5 physiological `g/dL` range. Rather than guessing a 10× conversion, we preserve the raw values and flag the uncertainty transparently."*

### 1:35 – 2:10 | Privacy & Trust Center
- **Screen:** `Privacy Center` tab — show the 5-node architecture flow, dropped identifier badges, and the `26/26` leak-scan matrix.
- **Voiceover:** *"Privacy is engineered into storage, not bolted onto the UI. We use full 256-bit domain-separated HMAC-SHA256 tokens (`PAT_`, `ENC_`, `PAY_`) with a gitignored secret key. Twenty patient columns and three exact medication cost floats are physically absent from `clinical_research.duckdb`. Our automated leak scanner passes 26 of 26 checks with zero PII hits. And we stay honest: pseudonymization is not anonymization, which is why the database stays behind a `k >= 10` aggregate API."*

### 2:10 – 2:55 | Verified Research Result (RQ-01)
- **Screen:** `RQ-01 Explorer` tab — let the 6-stage progressive funnel animate in; click Stage 6 (`66`), then point to Dual-Engine Verification and the Sensitivity chart.
- **Voiceover:** *"Here is RQ-01: how many adult patients with type 2 diabetes who started metformin had at least one HbA1c strictly above 5.7% on a later calendar day? Starting from 3,539 patients: 382 have SNOMED `44054006`, 215 started metformin, all 215 were 18 or older on their earliest `START` date, 206 had a later valid HbA1c, and **66** had a value strictly above 5.7%. Both DuckDB SQL and an independent Pandas implementation match exactly with zero symmetric difference. Our sensitivity chart shows why strict boundaries matter: `>= 5.7%` yields 68, and including same-day tests yields 70."*

### 2:55 – 3:25 | Protected Aggregate Query Explorer
- **Screen:** `Query Explorer` tab — run default **Type 2 Diabetes + Metformin grouped by Age Band**, show the bar chart and complementary suppression badge (if present). Mention blocked unsafe queries (`422` for extra fields / SQLi, uniform suppression for `< 10` or rare codes).
- **Voiceover:** *"Researchers can build custom aggregate queries only from approved catalog options containing at least 10 patients. Rare diagnoses never appear in dropdowns. Arbitrary SQL, `patient_id`, and incompatible units return HTTP 422, counts under 10 and zero return identical suppressed responses, and overlapping queries differing by fewer than 10 patients are blocked."*

### 3:25 – 3:45 | Wrap-Up & Honest Limitations
- **Screen:** Return briefly to `Overview` or `Methodology`.
- **Voiceover:** *"All 47 automated tests pass, covering validation, normalization, privacy, edge cases, dual-engine equality, and API security. Because this is a local synthetic demo, unauthenticated sessions and in-memory disclosure tracking are documented as explicit limitations for production deployment. Thanks for reviewing Meridian."*
