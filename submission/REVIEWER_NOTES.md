# Reviewer Notes — Meridian (Clinical Research Platform)

Thank you for reviewing **Meridian**, our submission for the Dumroo.ai Mini Clinical Data Platform challenge.

- **Synthetic dataset:** All figures are computed from the synthetic Coherent Data Set (`patients`, `conditions`, `medications`, `observations`; ~1.89M source rows). No real patient data is used.
- **Verified RQ-01 result:** **66 distinct adult patients** with type 2 diabetes (`44054006`) who started metformin had at least one HbA1c (`4548-4`, `%`) strictly above `5.7%` on a calendar day after their earliest metformin `START` date. Computed live via DuckDB SQL and independently verified with Pandas (`0` symmetric difference across patient tokens, funnel counts, dates, and age flags).
- **Privacy by design:** Domain-separated 256-bit HMAC-SHA256 pseudonymization, physical separation of `clinical_research.duckdb` from `private_audit.duckdb`, automated leak scanning (`26/26 PASS`, `0` hits), and a read-only FastAPI aggregate API enforcing `k >= 10`, uniform zero-vs-small-cell suppression, complementary suppression, and overlapping-query differencing checks.
- **Verification:** `47/47` automated pytest tests pass across ingestion, normalization, privacy, RQ-01 synthetic edge cases, dual-engine verification, API security, and Phase 7.1 hardening; frontend builds cleanly with `0` TypeScript errors.
- **Where to start:** Please see `README.md` for architecture, setup, and limitations, and the linked demo video for a ~3.5-minute end-to-end walkthrough.
