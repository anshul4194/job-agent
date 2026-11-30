"""Telegram commands, read by the worker every half minute.

    /scan     queue a scan now (same as the dashboard's Scan now button)
    /status   laptop, queue and today's LinkedIn budget
    /top      the 10 best New jobs
    /help     this list

Only messages from your own chat (TELEGRAM_CHAT_ID) are obeyed; anything else is
ignored and logged. The bot only queues tasks, like the dashboard.
"""

from __future__ import annotations

import json
import logging

from jobagent.config import STATE_DIR, get_settings
from jobagent.db import Store, new_task
from jobagent.models import Event, EventKind, JobStatus, TaskType
from jobagent.notify import telegram

log = logging.getLogger(__name__)

OFFSET_PATH = STATE_DIR / "telegram_offset.json"
HELP = "/scan  find new jobs now\n/status  queue and budget\n/top  best new jobs\n/help  this list"


def _load_offset() -> int | None:
    try:
        return json.loads(OFFSET_PATH.read_text(encoding="utf-8"))["offset"]
    except (OSError, ValueError, KeyError):
        return None


def _save_offset(offset: int) -> None:
    OFFSET_PATH.parent.mkdir(parents=True, exist_ok=True)
    OFFSET_PATH.write_text(json.dumps({"offset": offset}), encoding="utf-8")


def _status(store: Store) -> str:
    from jobagent.browser.budget import LinkedInBudget

    queued = sum(t["state"] == "queued" for t in store.list_tasks(200))
    needs = sum(t["state"] == "needs_user" for t in store.list_tasks(200))
    jobs = store.list_jobs()
    new = sum(j["status"] == JobStatus.NEW.value for j in jobs)
    b = LinkedInBudget()
    return (
        f"Laptop online. {queued} tasks queued, {needs} waiting for you.\n"
        f"{len(jobs)} jobs, {new} new.\n"
        f"LinkedIn today: {b.sessions} sessions, {b.views} page views."
    )


def _top(store: Store) -> str:
    jobs = [j for j in store.list_jobs() if j["status"] == JobStatus.NEW.value and j.get("score") is not None]
    if not jobs:
        return "No scored new jobs yet."
    lines = []
    for i, j in enumerate(jobs[:10], 1):
        lines.append(f"{i}. {j['score']} · {j['title']} · {j['company']}")
        if j.get("apply_url"):
            lines.append(f"   {j['apply_url']}")
    return "\n".join(lines)


def handle(text: str, store: Store) -> str:
    cmd = (text or "").strip().split()[0].split("@")[0].lower() if text and text.strip() else ""
    if cmd == "/scan":
        row = store.enqueue(new_task(TaskType.SCAN, "telegram"))
        return f"Scan queued ({row['id'][:8]}). The list arrives here when it's done."
    if cmd == "/status":
        return _status(store)
    if cmd == "/top":
        return _top(store)
    return HELP


def poll(store: Store) -> int:
    """Answer new commands. Returns how many messages were handled."""
    s = get_settings()
    if not s.telegram_ready:
        return 0
    offset = _load_offset()
    updates = telegram.get_updates(offset)
    if offset is None:
        # First run: skip the backlog (old "hi" messages, stale /scan) instead of acting on it.
        if updates:
            _save_offset(updates[-1]["update_id"] + 1)
        else:
            _save_offset(0)
        return 0
    handled = 0
    for u in updates:
        _save_offset(u["update_id"] + 1)
        msg = u.get("message") or {}
        chat = str((msg.get("chat") or {}).get("id", ""))
        if chat != str(s.telegram_chat_id):
            store.log_event(
                Event(
                    kind=EventKind.SECURITY,
                    agent="telegram",
                    message="Ignored a Telegram message from another chat",
                    details={"chat_id": chat, "from": (msg.get("from") or {}).get("username")},
                )
            )
            continue
        telegram.send(handle(msg.get("text", ""), store))
        handled += 1
    return handled
