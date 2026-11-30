"""Digest agent. After a scan, sends the day's top jobs to Telegram.

Task: `digest`, queued by the Scout at the end of a scan, payload
{"scan_id", "since", "report", "postings", "waits"}.

The Scout's `parse` tasks (and the `score` tasks they queue) must finish first.
While any are still queued, the digest re-queues itself behind them (a fresh
task, so it doesn't use up retries), at most MAX_WAITS times.
See README.md in this folder.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from jobagent.agents.base import Agent, AgentContext, AgentResult
from jobagent.db import new_task
from jobagent.models import JobStatus, Task, TaskType
from jobagent.notify import telegram
from jobagent.profile_store import current_profile_and_resume

MAX_WAITS = 30
TOP_N = 10
TELEGRAM_LIMIT = 4000  # Telegram allows 4096 characters per message


def _short(text: str | None, n: int) -> str:
    text = (text or "").strip()
    return text if len(text) <= n else text[: n - 1].rstrip() + "…"


def _reason_only(reason: str | None) -> str:
    """Drop the "(role 30 skills 20 ...)" breakdown; the dashboard shows it."""
    return (reason or "").split(" (role ")[0]


def build_message(jobs: list[dict], payload: dict, daily_min: int, dashboard_url: str | None = None) -> str:
    ist = datetime.now(UTC) + timedelta(hours=5, minutes=30)
    new = [j for j in jobs if j.get("status") == JobStatus.NEW.value]
    scored = sorted((j for j in new if j.get("score") is not None), key=lambda j: -j["score"])
    lines = [f"Job Agent · {ist:%a %d %b}, {ist:%I:%M %p} IST".replace(" 0", " ")]
    lines.append(f"{len(new)} new jobs from {payload.get('postings', 0)} postings.")
    if len(new) < daily_min:
        lines.append(f"Below your target of {daily_min} new jobs today.")
    problems = {k: v for k, v in (payload.get("report") or {}).items() if not v.endswith(" new")}
    for name, status in problems.items():
        lines.append(f"⚠ {name}: {_short(status, 120)}")
    if scored:
        lines.append("")
        lines.append(f"Top {min(TOP_N, len(scored))}:")
    for i, j in enumerate(scored[:TOP_N], 1):
        where = f" · {j['location']}" if j.get("location") else ""
        lines.append(f"{i}. {j['score']} · {_short(j['title'], 60)} · {_short(j['company'], 40)}{where}")
        reason = _reason_only(j.get("score_reason"))
        if reason:
            lines.append(f"   {_short(reason, 140)}")
        link = j.get("apply_url") or j.get("source_url")
        if link and not link.startswith("https://mail.google.com"):
            lines.append(f"   {link}")
    if dashboard_url:
        lines += ["", dashboard_url]
    msg = "\n".join(lines)
    return msg if len(msg) <= TELEGRAM_LIMIT else msg[: TELEGRAM_LIMIT - 1] + "…"


class DigestAgent(Agent):
    name = "digest"
    handles = (TaskType.DIGEST,)
    phase = 2

    def run(self, task: Task, ctx: AgentContext) -> AgentResult:
        p = task.payload
        waiting = ctx.store.count_queued_tasks([TaskType.PARSE.value, TaskType.SCORE.value])
        waits = int(p.get("waits", 0))
        if waiting and waits < MAX_WAITS:
            again = new_task(TaskType.DIGEST, task.requested_by, **{**p, "waits": waits + 1})
            return AgentResult(data={"waiting_for": waiting, "waits": waits}, next_tasks=[again])

        profile, _ = current_profile_and_resume(ctx.store)
        jobs = self._jobs_from_this_scan(ctx, p)
        msg = build_message(jobs, p, profile.preferences.daily_min_new_jobs, ctx.settings.dashboard_url)
        sent = telegram.send(msg)
        return AgentResult(data={"sent": sent, "jobs": len(jobs), "message": msg})

    @staticmethod
    def _jobs_from_this_scan(ctx: AgentContext, p: dict) -> list[dict]:
        """Only jobs this scan's parse tasks created, not ones from a scan that overlapped it."""
        since = p.get("since") or datetime.now(UTC).isoformat()
        scan_id = p.get("scan_id")
        if not scan_id:
            return ctx.store.list_jobs_since(since)
        ids: list[str] = []
        for t in ctx.store.tasks_since(TaskType.PARSE.value, since):
            if (t.get("payload") or {}).get("scan_id") == scan_id:
                ids += (t.get("result") or {}).get("created", [])
        jobs = [j for j in (ctx.store.get_job(i) for i in dict.fromkeys(ids)) if j]
        return sorted(jobs, key=lambda j: -(j.get("score") or -1))
