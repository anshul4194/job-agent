"""The coordinator: the worker loop that runs on your laptop.

    uv run jobagent worker

Every POLL_SECONDS it:
    1. writes a heartbeat (the dashboard shows "laptop online")
    2. claims the oldest queued task (atomically, so two workers never clash)
    3. routes it to the agent registered for that TaskType
    4. records the outcome:
         done        result saved, follow-up tasks queued
         needs_user  agent raised NeedsUser: "stuck" event + Telegram alert
         failed      exception: "error" event; retried up to MAX_ATTEMPTS
                     (except NotBuiltYet, which never retries)

Every HOUSEKEEPING_SECONDS it also:
    - queues the daily scan once it's past 8 AM IST (schedule.py)
    - answers Telegram commands such as /scan (notify/commands.py)

`run_once()` does one pass and is what the tests call.
"""

from __future__ import annotations

import logging
import time
import traceback

from jobagent import __version__
from jobagent.agents import AgentContext, NeedsUser, NotBuiltYet, build_registry
from jobagent.config import get_settings
from jobagent.db import Store, get_store
from jobagent.models import EventKind, Task, TaskState
from jobagent.notify import telegram

log = logging.getLogger("jobagent.coordinator")

MAX_ATTEMPTS = 3
HOUSEKEEPING_SECONDS = 30


class Coordinator:
    def __init__(self, store: Store | None = None, worker: str | None = None):
        settings = get_settings()
        self.store = store or get_store()
        self.worker = worker or settings.worker_name
        self.registry = build_registry()
        self.ctx = AgentContext(store=self.store, settings=settings, worker=self.worker)

    def run_once(self) -> dict | None:
        """Claim and run at most one task. Returns the task row, or None if the queue is empty."""
        self.store.heartbeat(self.worker, __version__)
        row = self.store.claim_next_task(self.worker, [t.value for t in self.registry])
        if not row:
            return None
        task = Task(**{k: v for k, v in row.items() if k in Task.model_fields})
        agent = self.registry[task.type]
        log.info("Task %s (%s) -> %s", task.id, task.type.value, agent.name)
        try:
            result = agent.run(task, self.ctx)
        except NeedsUser as e:
            self.store.finish_task(task.id, TaskState.NEEDS_USER, error=e.question)
            self.ctx.log(
                agent.name,
                e.question,
                kind=EventKind.STUCK,
                task=task,
                url=e.url,
                details=e.details,
                screenshot_path=e.screenshot_path,
            )
            telegram.send(f"Needs you ({agent.name}): {e.question}")
            return row
        except NotBuiltYet as e:
            self.store.finish_task(task.id, TaskState.FAILED, error=str(e))
            return row
        except Exception as e:  # noqa: BLE001 - any agent bug must not kill the loop
            tb = traceback.format_exc()
            log.exception("Task %s failed", task.id)
            self.ctx.log(
                agent.name,
                f"{type(e).__name__}: {e}",
                kind=EventKind.ERROR,
                task=task,
                details={"traceback": tb[-4000:]},
            )
            attempts = row.get("attempts", 1)
            if attempts < MAX_ATTEMPTS:
                self.store.requeue_task(task.id, error=str(e))
            else:
                self.store.finish_task(
                    task.id, TaskState.FAILED, error=f"Gave up after {attempts} tries: {e}"
                )
                telegram.send(f"Task failed ({agent.name}, {task.type.value}): {e}")
            return row

        self.store.finish_task(task.id, TaskState.DONE, result=result.data)
        for nxt in result.next_tasks:
            self.store.enqueue(nxt)
        return row

    def housekeeping(self) -> None:
        """Daily schedule and Telegram commands. Each part fails on its own without stopping the loop."""
        from jobagent import schedule
        from jobagent.notify import commands

        try:
            row = schedule.queue_daily_scan(self.store, get_settings().scan_hour_ist)
            if row:
                log.info("Queued the daily scan %s", row["id"])
        except Exception:  # noqa: BLE001
            log.exception("Schedule check failed")
        try:
            commands.poll(self.store)
        except Exception:  # noqa: BLE001
            log.exception("Telegram poll failed")

    def run_forever(self) -> None:
        poll = get_settings().poll_seconds
        log.info("Worker '%s' started (v%s). Ctrl+C to stop.", self.worker, __version__)
        last_housekeeping = 0.0
        while True:
            if time.monotonic() - last_housekeeping >= HOUSEKEEPING_SECONDS:
                self.housekeeping()
                last_housekeeping = time.monotonic()
            try:
                ran = self.run_once()
            except Exception:  # noqa: BLE001 - e.g. network down: wait and retry
                log.exception("Coordinator loop error; retrying in 30s")
                time.sleep(30)
                continue
            if ran is None:
                time.sleep(poll)
