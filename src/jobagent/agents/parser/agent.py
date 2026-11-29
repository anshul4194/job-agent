"""Parser agent. Turns a raw posting into a structured `Job` and merges duplicates. See README.md in this folder."""

from __future__ import annotations

from jobagent.agents.base import PlaceholderAgent
from jobagent.models import TaskType


class ParserAgent(PlaceholderAgent):
    name = "parser"
    handles = (TaskType.PARSE,)
    phase = 2
