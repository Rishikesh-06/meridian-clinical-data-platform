"""Typed audit ledger models and exact row-reconciliation checks.

Every row loaded from a source CSV must end up in exactly one bucket:
  - valid staged row (passed ingestion & validation)
  - deduplicated row (EXACT_DUPLICATE, first occurrence retained)
  - rejected row (failed schema/width/ID/FK/date/numeric validation)

No identifying values (names, SSNs, addresses, raw patient IDs) are allowed in
summary objects or rejected-row details.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any


class IngestionError(RuntimeError):
    """Raised when ingestion cannot safely proceed (e.g., missing file or bad header)."""


@dataclass(frozen=True)
class TableIngestionStats:
    """Aggregate, PII-free ingestion statistics for a single CSV table."""

    table_name: str
    filename: str
    source_rows: int
    valid_rows: int
    rejected_rows: int
    deduplicated_rows: int
    malformed_rows: int
    extra_columns_ignored: tuple[str, ...] = ()
    rejection_counts_by_reason: dict[str, int] = field(default_factory=dict)
    reconciled: bool = False

    def verify_reconciliation(self) -> None:
        """Raise IngestionError if even one source row is unaccounted for."""
        accounted = self.valid_rows + self.rejected_rows + self.deduplicated_rows
        if accounted != self.source_rows:
            raise IngestionError(
                f"Row reconciliation failed for '{self.table_name}': "
                f"source_rows={self.source_rows} != valid({self.valid_rows}) + "
                f"rejected({self.rejected_rows}) + deduplicated({self.deduplicated_rows}) "
                f"= {accounted}"
            )
        reason_total = sum(self.rejection_counts_by_reason.values())
        expected_audit_total = self.rejected_rows + self.deduplicated_rows
        if reason_total != expected_audit_total:
            raise IngestionError(
                f"Audit reason count mismatch for '{self.table_name}': "
                f"sum(reasons)={reason_total} != rejected+dedup={expected_audit_total}"
            )


@dataclass(frozen=True)
class IngestionSummary:
    """Complete safe JSON-serializable summary of a Phase 3 ingestion run."""

    run_id: str
    run_timestamp_utc: str
    reference_date: str
    staging_db_path: str
    tables: dict[str, TableIngestionStats]
    warnings: list[str]
    total_source_rows: int
    total_valid_rows: int
    total_rejected_rows: int
    total_deduplicated_rows: int
    all_tables_reconciled: bool

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)
