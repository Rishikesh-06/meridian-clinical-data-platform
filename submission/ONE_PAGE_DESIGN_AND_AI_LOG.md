# One-Page Design Summary & AI Usage Log — Meridian

**Project:** Meridian — Mini Clinical Data Platform (Dumroo.ai Hackathon, Problem 3)  
**Verified RQ-01 Result:** **66** distinct adult patients (`3,539` → `382` → `215` → `215` → `206` → **`66`**)

---

## 1. Architecture & Pipeline Design
Meridian uses a **two-database privacy-separated DuckDB architecture** orchestrated by a single command (`python -m src.cli run --data-dir <dir> --output-dir <out>`):
1. **Ingestion (`src/ingestion/`):** Reads all four CSVs strictly as `VARCHAR`, validates headers, rejects `STOP_BEFORE_START` (`70` med rows) and malformed rows, deduplicates exact full-row duplicates (`1,249` obs rows), checks FKs (`0` orphans), and verifies exact row reconciliation (`source = valid + rejected + deduplicated`).
2. **Normalization (`src/normalization/`):** Preserves literal `YYYY-MM-DD` calendar dates without timezone drift, extracts generic drug ingredients (`164` raw → `131` generic, combo-drug ready), maps unambiguous UCUM synonyms (`[iU]/L` → `U/L`; `mL/min` → `mL/min/{1.73_m2}`), preserves Globulin `10834-0` rows labeled `g/L` (`12,773` rows, range `2.0–3.5`) untouched with a warning flag rather than fabricating a 10× conversion, and flags post-death records transparently.
3. **Privacy (`src/privacy/`):** Drops **20** patient direct/quasi-identifier columns and **3** exact medication cost floats, assigns full 256-bit domain-separated HMAC-SHA256 tokens (`PAT_`, `ENC_`, `PAY_`, `ROW_`), isolates `clinical_research.duckdb` from `private_audit.duckdb`, and runs an automated leak scanner (**26/26 PASS, 0 hits**).
4. **Analytics & Verification (`src/analytics/`):** Answers RQ-01 via documented DuckDB SQL (`rq01.sql`) and independently via pure Pandas (`0` symmetric difference across tokens, funnel counts, dates, and age flags).
5. **Query API & Frontend (`src/api/`, `frontend/`):** Read-only FastAPI service (`extra="forbid"`, parameterized DuckDB, `k >= 10` uniform zero-vs-small-cell suppression, complementary suppression, overlapping-query differencing guard, sanitized `X-Session-ID`) powering the 6-tab Meridian React/TypeScript interface.

## 2. Omissions & Known Limitations
- **Synthetic dataset only:** Coherent Data Set (MITRE, CC BY 4.0); no real PHI.
- **No authenticated researcher identity:** In this local demo, `X-Session-ID` rotation across sessions is not prevented; production requires OIDC/JWT identity bound to the disclosure tracker.
- **In-memory differencing tracker:** Restarting FastAPI resets the rolling window (avoiding storing patient-ID sets on disk).
- **No differential privacy noise:** Exact counts `≥ 10` remain theoretically vulnerable to large-scale reconstruction attacks.
- **No public hosting:** Left undeployed intentionally rather than exposing local DuckDB without TLS and auth.

---

## 3. Honest AI Usage Log
| Area | How AI (Antigravity / Gemini) Was Used | What Went Wrong / Was Rejected | Human Verification & Corrections |
|---|---|---|---|
| **Architecture & Specs** | Drafted schema contracts, data processing rules, privacy design, and test strategy docs. | Initial draft suggested keeping exact medication cost floats (`total_cost`); rejected to reduce fingerprinting risk. | Verified all baseline counts against raw CSVs; kept exact cost floats out of `clinical_research.duckdb`. |
| **Phase 5 Privacy Pipeline** | Generated HMAC-SHA256 pseudonymizer, leak scanner, and DuckDB writer. | First run used row-by-row `executemany` for 371k medication rows and hung past 120s. | Replaced with bulk `pandas` DataFrame registration + SQL-native exact calendar age math; runtime dropped to `24.7s` with `26/26` leak checks passing. |
| **Phase 6 Diagnostics** | Ran inline PowerShell DuckDB checks for RQ-01 verification. | Nested PowerShell/SQL quoting failed twice (`*` cmdlet error, `%` parse error). | Moved verification cleanly into `src/analytics/research_query.py` and verified `66` across both DuckDB and Pandas. |
| **Phase 7 Frontend** | Generated React/Vite/TS/Tailwind/Recharts app and FastAPI backend. | First `npm install` hung inside network-isolated sandbox; `tsc` flagged 4 unused `React` imports. | Re-ran `npm install` outside sandbox, cleaned unused imports, verified `npm run build` (`0` errors) and live Vite proxy returning `66`. |
| **Browser Visual QA** | Attempted automated Chrome DevTools MCP screenshot capture. | Chrome remote debugging (`DevToolsActivePort`) was unavailable on host. | Refused to fabricate screenshots; documented honestly in audit report and provided manual verification steps. |
| **Phase 7.1 & Compliance** | Audited security controls and the official Problem 3 PDF. | Caught missing single-command `run` CLI, missing dedicated bad-input JSON report, missing AI log, and unsanitized `X-Session-ID`. | Sanitized `X-Session-ID`, added `run` command, built `bad_input_demo.py`, wrote this 1-pager, and re-ran full `pytest` suite. |
