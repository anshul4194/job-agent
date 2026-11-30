"""LinkedIn's daily budget: at most N sessions and about M page views per IST day.

Kept in `logs/state/linkedin_budget.json` on the laptop (only the laptop browses).
A "page view" is a full navigation (goto). Clicking a card in a list is not one.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

from jobagent.config import STATE_DIR


class BudgetExhausted(Exception):
    """Today's LinkedIn sessions or page views are used up. Not an error: try tomorrow."""


def ist_today() -> str:
    return (datetime.now(UTC) + timedelta(hours=5, minutes=30)).date().isoformat()


class LinkedInBudget:
    def __init__(self, max_sessions: int = 2, max_views: int = 60, path: Path | None = None):
        self.max_sessions = max_sessions
        self.max_views = max_views
        self.path = path or STATE_DIR / "linkedin_budget.json"
        self.in_session = False
        self.state = self._load()

    def _load(self) -> dict:
        try:
            state = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            state = {}
        if state.get("date") != ist_today():
            state = {"date": ist_today(), "sessions": 0, "views": 0}
        return state

    def _save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(self.state), encoding="utf-8")

    @property
    def sessions(self) -> int:
        return self.state["sessions"]

    @property
    def views(self) -> int:
        return self.state["views"]

    def remaining_views(self) -> int:
        return max(0, self.max_views - self.views)

    def view(self) -> None:
        """Call before every LinkedIn page load. Starts a session on the first one."""
        self.state = self._load()  # the date may have rolled over
        if not self.in_session:
            if self.sessions >= self.max_sessions:
                raise BudgetExhausted(
                    f"LinkedIn: {self.sessions} sessions already today (max {self.max_sessions})."
                )
            self.state["sessions"] += 1
            self.in_session = True
        if self.views >= self.max_views:
            raise BudgetExhausted(f"LinkedIn: {self.views} page views today (max {self.max_views}).")
        self.state["views"] += 1
        self._save()
