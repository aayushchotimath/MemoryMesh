"""Time helpers.

Valid time is stored as a day-level ISO date (YYYY-MM-DD). Transaction time is
stored as a UTC ISO-8601 timestamp so lexicographic ordering is chronological.
"""

from __future__ import annotations

from datetime import date, datetime, timezone
from typing import Any

from dateutil import parser as date_parser


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def utcnow_iso() -> str:
    return utcnow().strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def today_iso() -> str:
    return date.today().isoformat()


def to_date_str(value: Any, default: str | None = None) -> str:
    """Normalize a date/datetime/string to YYYY-MM-DD."""

    if value is None or value == "":
        if default is None:
            raise ValueError("a date is required")
        return default
    if isinstance(value, datetime):
        return value.date().isoformat()
    if isinstance(value, date):
        return value.isoformat()
    text = str(value).strip()
    if len(text) >= 10 and text[4] == "-" and text[7] == "-":
        try:
            return date.fromisoformat(text[:10]).isoformat()
        except ValueError:
            pass
    parsed = date_parser.parse(text, fuzzy=False)
    return parsed.date().isoformat()


_TS_FAST_RE = None


def to_timestamp_str(value: Any, default: str | None = None) -> str:
    """Normalize a datetime/string to a UTC-ish ISO timestamp string."""

    if value is None or value == "":
        if default is None:
            raise ValueError("a timestamp is required")
        return default
    if isinstance(value, datetime):
        dt = value
    elif isinstance(value, date):
        return f"{value.isoformat()}T00:00:00.000000Z"
    else:
        text = str(value).strip()
        n = len(text)
        if n == 27 and text[4] == "-" and text[7] == "-" and text[10] == "T" and text[19] == "." and text[26] == "Z":
            return text
        if n == 10 and text[4] == "-" and text[7] == "-":
            return f"{text}T00:00:00.000000Z"
        try:
            dt = datetime.fromisoformat(text[:-1] + "+00:00" if text.endswith("Z") else text)
        except ValueError:
            dt = date_parser.parse(text)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def parse_date(value: Any) -> date:
    return date.fromisoformat(to_date_str(value))


def age_days(older: str, newer: str | None = None) -> float:
    """Age in days between two date/datetime strings (newer - older)."""

    def as_dt(value: str) -> datetime:
        text = str(value)
        if len(text) == 10:
            return datetime.fromisoformat(text).replace(tzinfo=timezone.utc)
        return date_parser.parse(text)

    new_dt = as_dt(newer) if newer else utcnow()
    old_dt = as_dt(older)
    return max(0.0, (new_dt - old_dt).total_seconds() / 86400.0)


def in_interval(point: str, start: str, end: str | None) -> bool:
    """Half-open interval check: start <= point < end."""

    if point < start:
        return False
    if end is not None and point >= end:
        return False
    return True


def intervals_overlap(a_start: str, a_end: str | None, b_start: str, b_end: str | None) -> bool:
    """Half-open interval overlap. End == other start is clean succession."""

    if a_end is not None and b_start >= a_end:
        return False
    if b_end is not None and a_start >= b_end:
        return False
    return True
