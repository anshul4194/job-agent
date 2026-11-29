"""Scorer agent. Scores a job 0 to 100 against your profile and writes a one-line reason. See README.md in this folder."""

from __future__ import annotations

from jobagent.agents.base import PlaceholderAgent
from jobagent.models import TaskType


class ScorerAgent(PlaceholderAgent):
    name = "scorer"
    handles = (TaskType.SCORE,)
    phase = 2
