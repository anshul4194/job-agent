"""Turn "3h", "2 days ago", "Posted 1w ago", "Just now" into a UTC datetime."""

from __future__ import annotations

import re
from datetime import UTC, datetime, timedelta

_UNITS = {
    "s": 1 / 60, "sec": 1 / 60, "second": 1 / 60,
    "m": 1, "min": 1, "minute": 1, "mo": 30 * 24 * 60, "month": 30 * 24 * 60,
    "h": 60, "hr": 60, "hour": 60,
    "d": 24 * 60, "day": 24 * 60,
    "w": 7 * 24 * 60, "wk": 7 * 24 * 60, "week": 7 * 24 * 60,
}  # fmt: skip
_REL = re.compile(
    r"(\d+)\+?\s*(mo|months?|minutes?|mins?|m|hours?|hrs?|h|days?|d|weeks?|wks?|w|seconds?|secs?|s)\b", re.I
)


def parse_relative(text: str | None, now: datetime | None = None) -> datetime | None:
    if not text:
        return None
    now = now or datetime.now(UTC)
    t = text.lower()
    long = len(t) > 40
    recent = r"just now|few (seconds|minutes|hours) ago|moments? ago|posted today"
    if re.search(recent if long else recent + r"|today|\bnow\b", t):
        return now
    if ("posted yesterday" if long else "yesterday") in t:
        return now - timedelta(days=1)
    # In long text (a whole card) only trust "3 days ago" / "posted 3d", never "6 months experience".
    m = None
    if long:
        for cand in _REL.finditer(t):
            after, before = t[cand.end() : cand.end() + 6], t[max(0, cand.start() - 9) : cand.start()]
            if "ago" in after or "posted" in before:
                m = cand
                break
    else:
        m = _REL.search(t)
    if not m:
        return None
    unit = m.group(2).lower()
    key = unit if unit in _UNITS else unit.rstrip("s")
    if key not in _UNITS:
        key = {"mins": "min", "hrs": "hr", "wks": "wk", "secs": "sec"}.get(unit, unit[0])
    return now - timedelta(minutes=int(m.group(1)) * _UNITS[key])
