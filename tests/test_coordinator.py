from jobagent.agents import AgentResult, NeedsUser, build_registry
from jobagent.agents.base import Agent
from jobagent.coordinator import MAX_ATTEMPTS, Coordinator
from jobagent.db import new_task
from jobagent.models import Task, TaskType


def test_every_task_type_has_one_agent():
    registry = build_registry()
    assert set(registry) == set(TaskType)


def test_ping_roundtrip(store):
    c = Coordinator(store=store, worker="test")
    row = store.enqueue(new_task(TaskType.PING, "test"))
    assert c.run_once()["id"] == row["id"]
    done = store.get_task(row["id"])
    assert done["state"] == "done" and done["result"]["pong"] is True
    assert store.list_workers()[0]["name"] == "test"
    assert c.run_once() is None


def test_unbuilt_agent_fails_without_retry(store):
    c = Coordinator(store=store, worker="test")
    row = store.enqueue(new_task(TaskType.COVER_LETTER, "test"))
    c.run_once()
    t = store.get_task(row["id"])
    assert t["state"] == "failed" and "phase 3" in t["error"]
    assert c.run_once() is None


class _Boom(Agent):
    name = "boom"
    handles = (TaskType.PING,)

    def run(self, task: Task, ctx) -> AgentResult:
        raise RuntimeError("kaboom")


class _Ask(Agent):
    name = "ask"
    handles = (TaskType.PING,)

    def run(self, task: Task, ctx) -> AgentResult:
        raise NeedsUser("What is your notice period?", url="https://example.com/form")


def test_errors_retry_then_give_up(store):
    c = Coordinator(store=store, worker="test")
    c.registry = {TaskType.PING: _Boom()}
    row = store.enqueue(new_task(TaskType.PING, "test"))
    for _ in range(MAX_ATTEMPTS):
        c.run_once()
    t = store.get_task(row["id"])
    assert t["state"] == "failed" and t["attempts"] == MAX_ATTEMPTS
    assert c.run_once() is None
    assert len(store.list_events("error")) == MAX_ATTEMPTS


def test_needs_user_logs_stuck_event(store):
    c = Coordinator(store=store, worker="test")
    c.registry = {TaskType.PING: _Ask()}
    row = store.enqueue(new_task(TaskType.PING, "test"))
    c.run_once()
    assert store.get_task(row["id"])["state"] == "needs_user"
    stuck = store.list_events("stuck")
    assert stuck[0]["message"] == "What is your notice period?"
    assert stuck[0]["url"] == "https://example.com/form"


def test_render_resume_task_uploads_pdf(store):
    from jobagent.config import MASTER_RESUME_PATH, PROFILE_PATH

    if not (MASTER_RESUME_PATH.exists() and PROFILE_PATH.exists()):
        import pytest

        pytest.skip("private files missing")
    c = Coordinator(store=store, worker="test")
    row = store.enqueue(new_task(TaskType.RENDER_RESUME, "test"))
    c.run_once()
    t = store.get_task(row["id"])
    assert t["state"] == "done", t["error"]
    assert t["result"]["pages"] == 2
    assert store.list_files("resumes/master") == ["Anshul_Kandari_PM_Master.pdf"]
