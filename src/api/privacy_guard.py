"""Disclosure-control guard: k>=10, uniform suppression, complementary suppression, differencing guard.

Never discloses suppressed counts indirectly (0 and 1..9 share the exact same suppressed response).
"""

from __future__ import annotations

import hashlib
import json
import threading
import time
from collections import deque
from dataclasses import dataclass
from typing import Any

from src.config import MIN_CELL_COUNT

SUPPRESSED_LABEL = "Suppressed for privacy (< 10 patients)"


def suppress_single_count(count: int, k: int = MIN_CELL_COUNT) -> dict[str, Any]:
    """Uniform suppression: count < k (including 0) returns identical suppressed payload."""
    if count < k:
        return {
            "suppressed": True,
            "count": None,
            "reason": "SMALL_CELL_OR_ZERO_SUPPRESSED",
            "message": SUPPRESSED_LABEL,
        }
    return {
        "suppressed": False,
        "count": int(count),
        "reason": None,
        "message": None,
    }


def apply_complementary_suppression(
    rows: list[tuple[str, int]],
    k: int = MIN_CELL_COUNT,
) -> tuple[list[dict[str, Any]], bool]:
    """Suppress cells with count < k AND secondary-suppress the smallest safe cell.

    Prevents subtracting un-suppressed buckets from a total to recover a hidden cell.
    """
    primary_suppressed_idxs = {i for i, (_, cnt) in enumerate(rows) if cnt < k}
    suppressed_idxs = set(primary_suppressed_idxs)

    # Secondary (complementary) suppression if only 1 cell is primarily suppressed
    if len(primary_suppressed_idxs) == 1:
        candidates = [
            (cnt, i) for i, (_, cnt) in enumerate(rows) if i not in primary_suppressed_idxs
        ]
        if candidates:
            candidates.sort(key=lambda pair: (pair[0], pair[1]))
            suppressed_idxs.add(candidates[0][1])

    out: list[dict[str, Any]] = []
    for i, (label, cnt) in enumerate(rows):
        if i in suppressed_idxs:
            out.append(
                {
                    "group": label,
                    "count": None,
                    "suppressed": True,
                    "suppression_type": (
                        "PRIMARY" if i in primary_suppressed_idxs else "COMPLEMENTARY"
                    ),
                }
            )
        else:
            out.append(
                {
                    "group": label,
                    "count": int(cnt),
                    "suppressed": False,
                    "suppression_type": None,
                }
            )
    return out, bool(suppressed_idxs)


@dataclass(frozen=True)
class _TrackedQuery:
    signature: str
    cohort_ids: frozenset[str]
    ts: float


class QueryDisclosureTracker:
    """In-memory per-session differencing / overlapping-query protection.

    Detects when a new query's cohort overlaps an earlier query such that their
    symmetric difference exposes 1..(k-1) individuals (0 < |A Δ B| < k), and
    suppresses the response uniformly without disclosing the difference size.
    """

    def __init__(
        self,
        *,
        k: int = MIN_CELL_COUNT,
        max_history_per_session: int = 50,
        window_seconds: float = 3600.0,
    ) -> None:
        self._k = k
        self._max_history = max_history_per_session
        self._window = window_seconds
        self._lock = threading.Lock()
        self._sessions: dict[str, deque[_TrackedQuery]] = {}

    def _signature(self, query_payload: dict[str, Any]) -> str:
        canonical = json.dumps(query_payload, sort_keys=True, default=str)
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()

    def check_and_record(
        self,
        session_id: str,
        query_payload: dict[str, Any],
        cohort_ids: frozenset[str],
    ) -> tuple[bool, str | None]:
        """Return (allowed, block_reason). Identical repeated queries are allowed."""
        now = time.monotonic()
        sig = self._signature(query_payload)

        with self._lock:
            history = self._sessions.setdefault(
                session_id, deque(maxlen=self._max_history)
            )
            # Evict expired entries
            while history and (now - history[0].ts) > self._window:
                history.popleft()

            # Allow exact repeat of an identical query signature
            for prev in history:
                if prev.signature == sig:
                    return True, None

            # Check symmetric difference & set-difference against recent cohorts
            if len(cohort_ids) >= self._k:
                for prev in history:
                    sym_diff = len(cohort_ids ^ prev.cohort_ids)
                    if 0 < sym_diff < self._k:
                        return False, "DIFFERENCING_RISK_SUPPRESSED"
                    # Also block subset narrowing exposing 1..(k-1) patients
                    diff_a = len(cohort_ids - prev.cohort_ids)
                    diff_b = len(prev.cohort_ids - cohort_ids)
                    if (0 < diff_a < self._k and diff_b == 0) or (
                        0 < diff_b < self._k and diff_a == 0
                    ):
                        return False, "OVERLAPPING_QUERY_SUPPRESSED"

            history.append(_TrackedQuery(signature=sig, cohort_ids=cohort_ids, ts=now))
            return True, None

    def reset(self) -> None:
        with self._lock:
            self._sessions.clear()
