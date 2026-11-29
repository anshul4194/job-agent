"""Applicator agent. Fills an application form for a job you chose, stops whenever unsure, and submits only after you approve. See README.md in this folder."""

from __future__ import annotations

from jobagent.agents.base import PlaceholderAgent
from jobagent.models import TaskType


class ApplicatorAgent(PlaceholderAgent):
    name = "applicator"
    handles = (
        TaskType.APPLY,
        TaskType.SUBMIT,
    )
    phase = 4
