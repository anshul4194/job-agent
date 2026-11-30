"""All agents, and the registry the coordinator uses to route tasks.

To add an agent: create a folder here with agent.py + README.md, subclass
`Agent`, list its TaskTypes in `handles`, and add an instance to `ALL_AGENTS`.
"""

from __future__ import annotations

from jobagent.agents.applicator import ApplicatorAgent
from jobagent.agents.base import Agent, AgentContext, AgentResult, NeedsUser, NotBuiltYet
from jobagent.agents.cover_letter import CoverLetterAgent
from jobagent.agents.digest import DigestAgent
from jobagent.agents.outreach import OutreachAgent
from jobagent.agents.parser import ParserAgent
from jobagent.agents.resume_tailor import ResumeTailorAgent
from jobagent.agents.safety_guard import SafetyGuardAgent
from jobagent.agents.scorer import ScorerAgent
from jobagent.agents.scout import ScoutAgent
from jobagent.agents.system import SystemAgent
from jobagent.agents.tracker import TrackerAgent
from jobagent.models import TaskType

ALL_AGENTS: list[Agent] = [
    SystemAgent(),
    ScoutAgent(),
    SafetyGuardAgent(),
    ParserAgent(),
    ScorerAgent(),
    DigestAgent(),
    ResumeTailorAgent(),
    CoverLetterAgent(),
    ApplicatorAgent(),
    OutreachAgent(),
    TrackerAgent(),
]


def build_registry(agents: list[Agent] = ALL_AGENTS) -> dict[TaskType, Agent]:
    registry: dict[TaskType, Agent] = {}
    for agent in agents:
        for t in agent.handles:
            if t in registry:
                raise ValueError(f"{t} is handled by both {registry[t].name} and {agent.name}")
            registry[t] = agent
    return registry


__all__ = [
    "ALL_AGENTS",
    "Agent",
    "AgentContext",
    "AgentResult",
    "NeedsUser",
    "NotBuiltYet",
    "build_registry",
]
