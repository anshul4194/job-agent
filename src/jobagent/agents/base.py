"""The contract every agent follows.

An agent is a small class with:
    name        short id used in logs, e.g. "resume_tailor"
    handles     the TaskTypes it can run
    run(task, ctx) -> AgentResult

Agents never call each other. To hand work on, an agent returns follow-up
tasks in `AgentResult.next_tasks` and the coordinator queues them.
When an agent cannot continue without you (CAPTCHA, unknown form field,
login), it raises `NeedsUser`; the coordinator marks the task `needs_user`,
logs a "stuck" event and pings you on Telegram.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, ClassVar

from jobagent.config import Settings
from jobagent.db import Store
from jobagent.models import Event, EventKind, Task, TaskType


class NeedsUser(Exception):
    """Stop and ask Anshul. `question` is shown on the dashboard and in Telegram."""

    def __init__(
        self,
        question: str,
        url: str | None = None,
        details: dict | None = None,
        screenshot_path: str | None = None,
    ):
        super().__init__(question)
        self.question = question
        self.url = url
        self.details = details or {}
        self.screenshot_path = screenshot_path


class NotBuiltYet(Exception):
    """Raised by placeholder agents for phases that aren't built yet."""


@dataclass
class AgentContext:
    store: Store
    settings: Settings
    worker: str

    def log(
        self,
        agent: str,
        message: str,
        kind: EventKind = EventKind.INFO,
        task: Task | None = None,
        **extra: Any,
    ) -> None:
        self.store.log_event(
            Event(
                kind=kind,
                agent=agent,
                message=message,
                task_id=task.id if task else None,
                job_id=task.job_id if task else None,
                **extra,
            )
        )


@dataclass
class AgentResult:
    data: dict[str, Any] = field(default_factory=dict)
    next_tasks: list[Task] = field(default_factory=list)


class Agent:
    name: ClassVar[str] = "agent"
    handles: ClassVar[tuple[TaskType, ...]] = ()
    phase: ClassVar[int] = 1

    def run(self, task: Task, ctx: AgentContext) -> AgentResult:  # pragma: no cover - interface
        raise NotImplementedError


class PlaceholderAgent(Agent):
    """Used for agents planned in a later phase. Fails the task with a clear message."""

    def run(self, task: Task, ctx: AgentContext) -> AgentResult:
        raise NotBuiltYet(f"The {self.name} agent arrives in phase {self.phase}.")
