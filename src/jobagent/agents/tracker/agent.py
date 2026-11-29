"""Tracker agent. Reads recruiter replies in Gmail and moves job statuses forward. See README.md in this folder."""

from __future__ import annotations

from jobagent.agents.base import PlaceholderAgent
from jobagent.models import TaskType


class TrackerAgent(PlaceholderAgent):
    name = "tracker"
    handles = (TaskType.TRACK,)
    phase = 4
