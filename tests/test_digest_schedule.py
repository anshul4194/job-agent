from datetime import UTC, datetime

import jobagent.agents.digest.agent as digest_agent
from jobagent.agents.digest.agent import DigestAgent, build_message
from jobagent.db import new_task
from jobagent.models import Task, TaskState, TaskType
from jobagent.notify import commands
from jobagent.schedule import queue_daily_scan, scan_due


# --------------------------------------------------------------------------- digest
def test_digest_waits_for_parse_and_score(pstore, ctx):
    pstore.enqueue(new_task(TaskType.PARSE, "t"))
    res = DigestAgent().run(Task(type=TaskType.DIGEST, payload={"since": "2000-01-01", "waits": 2}), ctx)
    assert res.data["waiting_for"] == 1
    assert res.next_tasks[0].type == TaskType.DIGEST and res.next_tasks[0].payload["waits"] == 3


def test_digest_sends_top_jobs(pstore, ctx, monkeypatch):
    from jobagent.models import Job

    for i, score in enumerate([55, 91, 73]):
        row = pstore.upsert_job(
            Job(
                dedupe_key=f"k{i}",
                source="naukri",
                company=f"Co{i}",
                title=f"PM {i}",
                location="Mumbai",
                apply_url=f"https://jobs.lever.co/co{i}/1",
            )  # fmt: skip
        )
        pstore.update_job(
            row["id"], {"score": score, "score_reason": f"Reason {i}. Mumbai, tier 2. (role 30)"}
        )
    sent = []
    monkeypatch.setattr(digest_agent.telegram, "send", lambda text: sent.append(text) or True)
    payload = {
        "since": "2000-01-01",
        "postings": 3,
        "report": {"naukri": "3 new", "linkedin_posts": "needs you: x"},
    }
    res = DigestAgent().run(Task(type=TaskType.DIGEST, payload=payload), ctx)
    assert res.data["sent"] is True
    msg = sent[0]
    assert msg.index("91 · PM 1") < msg.index("73 · PM 2") < msg.index("55 · PM 0")
    assert "Reason 1. Mumbai, tier 2" in msg and "(role 30)" not in msg
    assert "linkedin_posts: needs you" in msg and "naukri" not in msg.split("Top")[0].split("postings.")[1]
    assert "Below your target of 10" in msg


def test_digest_message_fits_telegram():
    jobs = [
        {
            "status": "New",
            "score": 80,
            "title": "T" * 300,
            "company": "C" * 300,
            "score_reason": "R" * 500,
            "apply_url": "https://x.example/" + "a" * 500,
        }  # fmt: skip
    ] * 30
    assert len(build_message(jobs, {}, 10)) <= 4000


# --------------------------------------------------------------------------- schedule
def test_scan_due_after_8_ist_once_a_day(store):
    before = datetime(2026, 11, 30, 2, 0, tzinfo=UTC)  # 07:30 IST
    after = datetime(2026, 11, 30, 2, 45, tzinfo=UTC)  # 08:15 IST
    assert not scan_due(store, 8, before)
    assert scan_due(store, 8, after)
    store.enqueue(new_task(TaskType.SCAN, "dashboard"))  # a manual scan doesn't count
    assert queue_daily_scan(store, 8, after) is not None
    assert queue_daily_scan(store, 8, after) is None


def test_scan_due_next_day(store, monkeypatch):
    import jobagent.db as db

    monkeypatch.setattr(db, "_now", lambda: "2026-11-29T03:00:00+00:00")  # yesterday 08:30 IST
    store.enqueue(new_task(TaskType.SCAN, "schedule"))
    assert scan_due(store, 8, datetime(2026, 11, 30, 3, 0, tzinfo=UTC))


# --------------------------------------------------------------------------- telegram commands
def test_scan_command_queues_scan(store):
    assert "Scan queued" in commands.handle("/scan", store)
    assert [t["requested_by"] for t in store.tasks.values()] == ["telegram"]
    assert "/scan" in commands.handle("hello", store)


def test_poll_obeys_only_own_chat(store, monkeypatch):
    from jobagent.config import get_settings

    s = get_settings()
    monkeypatch.setattr(s, "telegram_bot_token", "t")
    monkeypatch.setattr(s, "telegram_chat_id", "42")
    replies = []
    monkeypatch.setattr(commands.telegram, "send", lambda text: replies.append(text) or True)
    backlog = [{"update_id": 1, "message": {"chat": {"id": 42}, "text": "/scan"}}]
    monkeypatch.setattr(
        commands.telegram, "get_updates", lambda offset=None: backlog if offset is None else new
    )
    new = [
        {"update_id": 2, "message": {"chat": {"id": 42}, "text": "/scan"}},
        {"update_id": 3, "message": {"chat": {"id": 999}, "text": "/scan"}},
    ]
    assert commands.poll(store) == 0  # first run skips the backlog
    assert commands.poll(store) == 1
    assert len(store.tasks) == 1 and len(replies) == 1
    assert store.list_events("security")[0]["details"]["chat_id"] == "999"


def test_digest_counts_only_its_own_scan(pstore, ctx, monkeypatch):
    from jobagent.models import Job

    mine = pstore.upsert_job(Job(dedupe_key="a", source="naukri", company="A", title="PM A"))
    other = pstore.upsert_job(Job(dedupe_key="b", source="naukri", company="B", title="PM B"))
    for scan, job in (("s1", mine), ("s2", other)):
        t = pstore.enqueue(new_task(TaskType.PARSE, "t", scan_id=scan))
        pstore.finish_task(t["id"], TaskState.DONE, {"created": [job["id"]]})
    sent = []
    monkeypatch.setattr(digest_agent.telegram, "send", lambda text: sent.append(text) or True)
    res = DigestAgent().run(Task(type=TaskType.DIGEST, payload={"since": "2000-01-01", "scan_id": "s1"}), ctx)
    assert res.data["jobs"] == 1 and "1 new jobs" in sent[0]
