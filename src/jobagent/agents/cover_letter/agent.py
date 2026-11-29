"""Cover letter agent. Writes a short cover letter from the tailored resume and the JD, on request. See README.md in this folder."""

from __future__ import annotations

from jobagent.agents.base import PlaceholderAgent
from jobagent.models import TaskType


class CoverLetterAgent(PlaceholderAgent):
    name = "cover_letter"
    handles = (TaskType.COVER_LETTER,)
    phase = 3
