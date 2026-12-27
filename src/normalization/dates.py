"""Calendar-date and timestamp normalization utilities (Phase 4).

Key design rule from the specification PDF:
  "Use the calendar dates as written in the files."

Therefore:
- Literal calendar dates are always extracted from the YYYY-MM-DD prefix with
  ZERO timezone conversion (e.g., '2020-05-01T23:30:00Z' -> date(2020, 5, 1)).
- Raw UTC timestamps are preserved separately in the private normalized store so
  sub-day precision is never lost.
- Age calculations use exact calendar month/day comparison (leap-year safe).
"""

from __future__ import annotations

import re
from datetime import date, datetime, timedelta, timezone

_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_UTC_TS_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?Z$")

# Observation codes expected to occur on/after DEATHDATE in Synthea data
EXPECTED_POST_DEATH_CODES: frozenset[str] = frozenset({"69453-9", "DALY", "QALY", "QOLS"})


def parse_literal_date(raw: str | None) -> date | None:
    """Parse literal YYYY-MM-DD calendar date from a date or UTC timestamp string.

    Returns None for empty strings. Raises ValueError for malformed/impossible dates.
    """
    if raw is None:
        return None
    s = raw.strip()
    if s == "":
        return None
    if not (_DATE_RE.match(s) or _UTC_TS_RE.match(s)):
        raise ValueError(f"Unsupported date/timestamp format: {s!r}")
    return date.fromisoformat(s[:10])


def parse_utc_timestamp(raw: str | None) -> datetime | None:
    """Parse full UTC timestamp if present; returns None for blank or date-only strings."""
    if raw is None:
        return None
    s = raw.strip()
    if s == "" or _DATE_RE.match(s):
        return None
    if not _UTC_TS_RE.match(s):
        raise ValueError(f"Unsupported UTC timestamp format: {s!r}")
    return datetime.fromisoformat(s.replace("Z", "+00:00")).astimezone(timezone.utc)


def compute_exact_age_years(birth_date: date, event_date: date) -> int:
    """Compute exact completed calendar years between birth_date and event_date.

    Leap-year convention (standard clinical/legal age of majority):
    A person born on 2000-02-29 has completed 18 years on 2018-03-01, NOT 2018-02-28,
    because (2, 28) < (2, 29).
    """
    if event_date < birth_date:
        raise ValueError("event_date cannot precede birth_date")
    years = event_date.year - birth_date.year
    if (event_date.month, event_date.day) < (birth_date.month, birth_date.day):
        years -= 1
    return years


def classify_post_death_flag(
    event_date: date,
    death_date: date | None,
    code: str | None = None,
) -> str:
    """Classify an event occurring after DEATHDATE without discarding it (Decision 3).

    Returns one of:
    - 'NONE'                         : patient alive or event <= death_date
    - 'POST_DEATH_EXPECTED'          : expected death/summary record (69453-9, DALY, QALY, QOLS)
    - 'POST_DEATH_TIMEZONE_BOUNDARY' : event_date == death_date + 1 day (likely UTC offset)
    - 'POST_DEATH_CLINICAL'          : clinical event > 1 day after death_date
    """
    if death_date is None or event_date <= death_date:
        return "NONE"
    if code is not None and code.strip() in EXPECTED_POST_DEATH_CODES:
        return "POST_DEATH_EXPECTED"
    if event_date == death_date + timedelta(days=1):
        return "POST_DEATH_TIMEZONE_BOUNDARY"
    return "POST_DEATH_CLINICAL"
