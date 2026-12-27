# RQ-01 Analytics & Independent Verification Report

- **Generated (UTC):** 2026-12-27T16:27:33.845645+00:00
- **Research DB:** `clinical_research.duckdb` (de-identified, read-only)
- **Dual-Engine Match:** `PASS`

## 1. Research Question & Answer

> How many patients were aged 18 or older when they started metformin, had type 2 diabetes, and had at least one HbA1c result strictly greater than 5.7% on a calendar day after their first metformin date?

### Final Answer: **66** distinct patients

## 2. Cohort Funnel (Aggregate Only)

| Stage | Count |
|---|---:|
| Total patients in researcher DB | 3,539 |
| Type 2 diabetes (`44054006`) | 382 |
| Metformin (generic ingredient match) | 215 |
| Both type 2 diabetes AND metformin | 215 |
| Age >= 18 on first metformin START date | 215 |
| Any valid HbA1c (`4548-4`, `%`) strictly after first metformin | 206 |
| **HbA1c > 5.7% strictly after first metformin (Final)** | **66** |
| Total qualifying HbA1c observations | 658 |

## 3. Dual-Engine Verification

| Check | Status |
|---|---|
| DuckDB SQL runtime | 0.4096 s |
| Independent Pandas runtime | 0.7006 s |
| Final count match | `True` |
| Eligible patient-token set match (in memory) | `True` |
| Intermediate funnel counts match | `True` |
| First metformin dates match | `True` |
| Age eligibility flags match | `True` |

## 4. Sensitivity & Boundary Checks

| Metric | Count |
|---|---:|
| Metformin patients via RxNorm `860975` | 215 |
| Metformin patients via generic ingredient match | 215 |
| Combination metformin medication rows | 0 |
| HbA1c observations exactly `5.7%` after start | 124 |
| HbA1c observations `> 5.7%` on same calendar day | 17 |
| Patients if threshold were `>= 5.7%` | 68 |
| Patients if same-day HbA1c were included | 70 |
| Post-death flagged metformin rows | 1 |
| Post-death flagged HbA1c rows | 0 |

## 5. Limitations & Non-Causal Note

- Strictly greater than `5.7%` follows the specification (ADA prediabetes cutoff; exact `5.7` excluded).
- Same-day HbA1c tests are excluded because timestamp order relative to prescription initiation cannot be assumed from calendar dates alone.
- Post-death flagged records (`POST_DEATH_TIMEZONE_BOUNDARY`) are retained and tracked transparently; no silent drops occur.
- Missing/invalid clinical dates are excluded by Phase 3 validation and explicit `IS NOT NULL` guards.
- This is a descriptive count from synthetic observational records (**Coherent Data Set**); no causal inference about metformin efficacy is made.
