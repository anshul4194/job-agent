"""Safety guard. Checks every link and attachment before any agent opens it.

It's a library, not a queue consumer (`handles` is empty): the Scout, Parser
and (phase 4) Applicator call `guard.check_urls()` / `guard.safe_urls()`
directly. See README.md and guard.py in this folder.
"""

from __future__ import annotations

from jobagent.agents.base import Agent
from jobagent.agents.safety_guard.guard import Verdict, check_url, check_urls, safe_urls


class SafetyGuardAgent(Agent):
    name = "safety_guard"
    handles = ()
    phase = 2

    check_url = staticmethod(check_url)
    check_urls = staticmethod(check_urls)
    safe_urls = staticmethod(safe_urls)


__all__ = ["SafetyGuardAgent", "Verdict", "check_url", "check_urls", "safe_urls"]
