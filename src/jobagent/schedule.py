"""The daily scan. The worker checks this every half minute.

A scan is due once the IST clock passes SCAN_HOUR_IST (8 AM by default) and no
schedule-requested scan exists yet for today's IST date. If the laptop was
asleep at 8, the scan runs on the first check after it wakes.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from jobagent.db import Store, new_task
from jobagent.models import TaskType

IST_OFFSET = timedelta(hours=5, minutes=30)


def ist_midnight_utc(now: datetime) -> datetime:
    """Start of today's IST date, as a UTC time."""
    ist = now + IST_OFFSET
    return ist.replace(hour=0, minute=0, second=0, microsecond=0) - IST_OFFSET


def scan_due(store: Store, hour_ist: int, now: datetime | None = None) -> bool:
    now = now or datetime.now(UTC)
    if (now + IST_OFFSET).hour < hour_ist:
        return False
    today = store.tasks_since(TaskType.SCAN.value, ist_midnight_utc(now).isoformat())
    return not any(t.get("requested_by") == "schedule" for t in today)


def queue_daily_scan(store: Store, hour_ist: int, now: datetime | None = None) -> dict | None:
    """Queue today's scan if it's due. Returns the task row, or None."""
    if not scan_due(store, hour_ist, now):
        return None
    return store.enqueue(new_task(TaskType.SCAN, "schedule"))
