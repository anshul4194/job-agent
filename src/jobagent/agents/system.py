"""Built-in housekeeping tasks (not one of the nine planned agents)."""

from __future__ import annotations

import platform

from jobagent import __version__
from jobagent.agents.base import Agent, AgentContext, AgentResult
from jobagent.models import Task, TaskType


class SystemAgent(Agent):
    name = "system"
    handles = (TaskType.PING,)

    def run(self, task: Task, ctx: AgentContext) -> AgentResult:
        return AgentResult(
            data={"pong": True, "worker": ctx.worker, "version": __version__, "host": platform.node()}
        )
