"""Scout agent. Finds new job postings and hands each one to the Parser.

Task: `scan`, payload {"sources": [...]} (optional; default = profile.scout.sources).
Result: {"report": {source: "12 new" | "skipped: ..." | "needs you: ..." | "error: ..."},
         "queued": n, "links_blocked": n}
Follow-ups: one `parse` task per posting, then one `digest` task.

A problem with one source never stops the others. A LinkedIn security check or
sign-in wall stops both LinkedIn sources for this scan (hard rule 7), logs a
`stuck` event and alerts you on Telegram. See README.md in this folder.
"""

from __future__ import annotations

import logging
import traceback
from datetime import UTC, datetime

from jobagent.agents.base import Agent, AgentContext, AgentResult, NeedsUser
from jobagent.agents.safety_guard.guard import check_urls
from jobagent.agents.scout.sources import SOURCES, ScanSession, Source
from jobagent.db import new_task
from jobagent.models import EventKind, RawPosting, Task, TaskType
from jobagent.notify import telegram
from jobagent.profile_store import current_profile_and_resume

log = logging.getLogger(__name__)


def collect_from(source: Source, scan: ScanSession) -> list[RawPosting]:
    """Run one source. Tests monkeypatch this."""
    return source.collect(scan)


class ScoutAgent(Agent):
    name = "scout"
    handles = (TaskType.SCAN,)
    phase = 2

    def run(self, task: Task, ctx: AgentContext) -> AgentResult:
        from jobagent.browser import BudgetExhausted

        started = datetime.now(UTC).isoformat()
        profile, _ = current_profile_and_resume(ctx.store)
        names = task.payload.get("sources") or profile.scout.sources
        scan = ScanSession(ctx, profile, known_urls=ctx.store.recent_seen_urls())
        report: dict[str, str] = {}
        postings: list[RawPosting] = []
        linkedin_stop: str | None = None

        try:
            for name in names:
                source = SOURCES.get(name)
                if source is None:
                    report[name] = "unknown source"
                    continue
                if source.linkedin and linkedin_stop:
                    report[name] = f"skipped: {linkedin_stop}"
                    continue
                try:
                    found = collect_from(source, scan)
                except BudgetExhausted as e:
                    report[name] = f"skipped: {e}"
                    linkedin_stop = linkedin_stop or (str(e) if source.linkedin else None)
                    continue
                except NeedsUser as e:
                    report[name] = f"needs you: {e.question}"
                    self._stuck(ctx, task, name, e)
                    if source.linkedin:
                        linkedin_stop = "LinkedIn stopped after a security check or sign-in wall"
                    continue
                except Exception as e:  # noqa: BLE001 - one broken source must not end the scan
                    log.exception("Source %s failed", name)
                    report[name] = f"error: {type(e).__name__}: {e}"[:300]
                    ctx.log(
                        name,
                        f"Source failed: {type(e).__name__}: {e}",
                        kind=EventKind.ERROR,
                        task=task,
                        details={"traceback": traceback.format_exc()[-4000:]},
                    )
                    continue
                report[name] = f"{len(found)} new"
                postings += found
        finally:
            scan.close()

        postings, blocked = self._clear_links(postings, ctx, task)
        ctx.store.mark_seen([p.source_url for p in postings if p.source_url], "scout")
        parse_tasks = [
            new_task(
                TaskType.PARSE,
                f"agent:{self.name}",
                posting=p.model_dump(mode="json"),
                scan_id=task.id,
            )
            for p in postings
        ]
        digest = new_task(
            TaskType.DIGEST,
            f"agent:{self.name}",
            scan_id=task.id,
            since=started,
            report=report,
            postings=len(postings),
            scan_requested_by=task.requested_by,
        )
        ctx.log(self.name, f"Scan finished: {len(postings)} postings queued. {report}", task=task)
        return AgentResult(
            data={"report": report, "queued": len(postings), "links_blocked": blocked},
            next_tasks=[*parse_tasks, digest],
        )

    # ----------------------------------------------------------------------- helpers
    @staticmethod
    def _clear_links(
        postings: list[RawPosting], ctx: AgentContext, task: Task
    ) -> tuple[list[RawPosting], int]:
        """Drop duplicate postings, then pass every link through the Safety guard in one batch."""
        unique: dict[str, RawPosting] = {}
        for p in postings:
            unique.setdefault(p.source_url or f"text:{hash(p.text)}", p)
        all_urls = [u for p in unique.values() for u in p.urls]
        verdicts = check_urls(all_urls)  # one Safe Browsing call; events are logged below, per posting
        blocked = 0
        for p in unique.values():
            kept = []
            for u in p.urls:
                v = verdicts.get(u.strip())
                if v and v.ok:
                    kept.append(v.url)
                elif v and v.reason != "not a web link":
                    blocked += 1
                    ctx.log(
                        "safety_guard",
                        f"Blocked link: {v.reason}",
                        kind=EventKind.SECURITY,
                        task=task,
                        url=u,
                        details={"reason": v.reason, "found_in": p.source_url, "source": p.source.value},
                    )
            p.urls = list(dict.fromkeys(kept))
        return list(unique.values()), blocked

    def _stuck(self, ctx: AgentContext, task: Task, source: str, e: NeedsUser) -> None:
        ctx.log(
            self.name,
            f"{source}: {e.question}",
            kind=EventKind.STUCK,
            task=task,
            url=e.url,
            details={**e.details, "source": source},
            screenshot_path=e.screenshot_path,
        )
        telegram.send(f"Needs you (scout, {source}): {e.question}")
