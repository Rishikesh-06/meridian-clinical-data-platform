# Meridian — 3-Minute Live Hackathon Demo Script

> **Goal:** Walk judges smoothly from raw clinical CSVs through validation, normalization, pseudonymization, dual-engine verification, and the privacy-protected research platform.

---

## 0:00 – 0:30 | Opening & Research Briefing (**Overview** tab)
- *"Meet **Meridian** — a privacy-by-design clinical research platform built over 1.89 million synthetic EHR records from the Coherent Data Set."*
- Point to the **Hero Banner** and the **66 distinct patients** focal panel:
  - *"Our headline verified finding answers RQ-01: **66 adult patients** with type 2 diabetes who started metformin had at least one HbA1c strictly above 5.7% on a calendar day after initiation — 30.7% of the 215 adult T2D + metformin starters."*
- Point to the **Row-Level Reconciliation chart**:
  - *"Zero silent drops: every single source row is accounted for across patients, conditions, medications, and observations."*

## 0:30 – 1:15 | Clinical Cohort Journey (**RQ-01 Explorer** tab)
- Click **RQ-01 Explorer**. Let the progressive 6-stage funnel animate in.
- Walk through the stages: `3,539` → `382` (SNOMED `44054006`) → `215` (T2D + metformin) → `215` (age ≥ 18 at earliest `START`) → `206` (later valid HbA1c) → **`66`** (strictly `> 5.7%`).
- Click the **Final** stage to highlight the filter expression, then point to the **Dual-Engine Verification badge**:
  - *"DuckDB SQL and an independent Pandas implementation agree exactly — 0 patient-token symmetric difference."*
- Briefly highlight the **Sensitivity & Boundary chart**: `>= 5.7%` would yield `68`; including same-day tests would yield `70`.

## 1:15 – 1:50 | Data Quality Rigor (**Data Quality** tab)
- Show the **Globulin `10834-0` Suspected Unit Mislabel** card:
  - *"12,773 rows labeled `g/L` actually sit in the 2.0–3.5 physiological `g/dL` range. Instead of guessing a 10× conversion, we preserve the raw values and flag them transparently."*
- Point out the **Rule Impact Summary** (`70` `STOP_BEFORE_START` rejections, `1,249` `EXACT_DUPLICATE` removals, post-death timezone-boundary flags).

## 1:50 – 2:30 | Privacy by Design (**Privacy Center** tab)
- Walk across the visual pipeline: `Raw CSVs → Validation → HMAC-SHA256 → Split DBs → k ≥ 10 API`.
- Highlight:
  - **26/26 automated leak checks PASSED (0 PII hits)**
  - **20 patient columns + 3 exact medication cost columns** physically absent from `clinical_research.duckdb`
  - Honest note: *"Pseudonymization is not anonymization — which is why we isolate `clinical_research.duckdb` behind a disclosure-protected API."*

## 2:30 – 3:00 | Live Protected Query (**Query Explorer** tab)
- Run the pre-selected **Type 2 Diabetes + Metformin grouped by Age Band** query.
- Show the clean bar chart and complementary suppression badge when any bucket is `< 10`.
- Mention that rare diagnosis codes (`< 10` patients) never even appear in the dropdown catalog, SQL injection is blocked by strict Pydantic validation + parameterized DuckDB queries, and overlapping differencing queries are uniformly suppressed.
- Close on the **Methodology** tab noting full reproducibility (`run_id`, reference cutoff date, and `pytest` verification).
