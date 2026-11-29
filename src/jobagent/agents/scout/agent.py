"""Scout agent. Finds new job postings and hands each raw posting to the Safety guard. See README.md in this folder."""

from __future__ import annotations

from jobagent.agents.base import PlaceholderAgent
from jobagent.models import TaskType


class ScoutAgent(PlaceholderAgent):
    name = "scout"
    handles = (TaskType.SCAN,)
    phase = 2
