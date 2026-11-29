"""Safety guard agent. Checks every link and attachment before any agent opens it. Suspicious ones are skipped and logged. See README.md in this folder."""

from __future__ import annotations

from jobagent.agents.base import PlaceholderAgent


class SafetyGuardAgent(PlaceholderAgent):
    name = "safety_guard"
    handles = ()
    phase = 2
