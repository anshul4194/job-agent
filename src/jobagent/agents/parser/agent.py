"""Parser agent. Turns a raw posting into structured `Job` rows and merges duplicates.

Task payload: {"posting": RawPosting, "scan_id": "<scan task id>"}
Result: {"created": [...], "merged": [...], "dropped": [{"title", "company", "reason"}]}

See README.md in this folder.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta

from pydantic import BaseModel, Field

from jobagent import llm
from jobagent.agents.base import Agent, AgentContext, AgentResult
from jobagent.agents.parser.dedupe import (
    apply_url_rank,
    as_datetime,
    dedupe_key,
    drop_reason,
    merge_fields,
)
from jobagent.agents.safety_guard.guard import safe_urls
from jobagent.db import new_task
from jobagent.models import ApplyMethod, Job, RawPosting, Task, TaskType
from jobagent.profile_store import current_profile_and_resume

MAX_TEXT = 12_000
MAX_JD = 15_000


# --------------------------------------------------------------------------- LLM schema
class ParsedJob(BaseModel):
    company: str
    title: str
    location: str | None = None
    remote: bool | None = None
    salary_text: str | None = None
    posted_date: date | None = None
    apply_method: ApplyMethod = ApplyMethod.UNKNOWN
    apply_url: str | None = None
    contact_email: str | None = None
    product_role: bool = True
    years_min: int | None = None
    years_max: int | None = None
    summary: str | None = None
    key_requirements: list[str] = Field(default_factory=list)
    description: str | None = None


class ParsedPosting(BaseModel):
    is_hiring_post: bool
    jobs: list[ParsedJob] = Field(default_factory=list)


SYSTEM = """You extract job openings from text for a job seeker. Reply with JSON only.
Never invent facts: use null when the text doesn't say. Copy URLs and emails exactly as written."""

PROMPT = """Today is {today}. Source: {source}.{poster}

Return JSON:
{{"is_hiring_post": true|false,   // false for opinions, news, people looking for jobs, ads
  "jobs": [{{
    "company": "hiring company (not the recruiter or job board)",
    "title": "job title as written",
    "location": "City, Country" or null,
    "remote": true|false|null,
    "salary_text": "as written" or null,
    "posted_date": "YYYY-MM-DD" or null (work out "3 days ago" from today),
    "apply_method": "apply_link"|"email"|"dm"|"unknown",  // dm = asks to message the poster
    "apply_url": one URL from the LINKS list that applies to this job, or null,
    "contact_email": "address to send a resume to" or null,
    "product_role": true if it is a product management role (PM, Senior PM, Group PM, Product Lead, Head of Product, Product Owner),
    "years_min": minimum years of experience asked, or null,
    "years_max": maximum years, or null,
    "summary": "3 short lines: what the role does, team or product, anything notable",
    "key_requirements": ["up to 8 short requirement phrases"],
    "description": "the part of the text about this job, verbatim, at most 1500 characters"
  }}]}}

One entry per distinct opening. An alert email may list many; a post may list several.

LINKS:
{links}

TEXT:
{text}"""


def extract(raw: RawPosting) -> ParsedPosting:
    """One Gemini call. Tests monkeypatch this function."""
    today = (datetime.now(UTC) + timedelta(hours=5, minutes=30)).date().isoformat()
    poster = f" Posted by: {raw.poster_name}." if raw.poster_name else ""
    hints = ", ".join(
        f"{k}: {v}"
        for k, v in (("company", raw.company), ("title", raw.title), ("location", raw.location))
        if v
    )
    text = (f"[Card fields: {hints}]\n" if hints else "") + raw.text[:MAX_TEXT]
    prompt = PROMPT.format(
        today=today,
        source=raw.source.value,
        poster=poster,
        links="\n".join(raw.urls[:40]) or "(none)",
        text=text,
    )
    return llm.gemini_json(prompt, ParsedPosting, system=SYSTEM)


# --------------------------------------------------------------------------- agent
class ParserAgent(Agent):
    name = "parser"
    handles = (TaskType.PARSE,)
    phase = 2

    def run(self, task: Task, ctx: AgentContext) -> AgentResult:
        raw = RawPosting(**task.payload["posting"])
        scan_id = task.payload.get("scan_id")
        profile, _ = current_profile_and_resume(ctx.store)
        result: dict = {"created": [], "merged": [], "dropped": []}
        next_tasks: list[Task] = []

        # A second sighting with card fields: merge without spending an LLM call.
        if raw.company and raw.title:
            existing = ctx.store.find_job(dedupe_key(raw.company, raw.title, raw.location))
            if existing:
                self._merge(ctx, existing, self._job_from_hints(raw))
                result["merged"].append(existing["id"])
                return AgentResult(data=result)

        parsed = extract(raw)
        if not parsed.is_hiring_post or not parsed.jobs:
            result["dropped"].append({"title": raw.title, "company": raw.company, "reason": "not a job post"})
            return AgentResult(data=result)

        for pj in parsed.jobs:
            job = self._to_job(raw, pj, ctx, several=len(parsed.jobs) > 1)
            if not pj.product_role:
                reason = "not a product role"
            else:
                reason = drop_reason(
                    profile.preferences, job.company, job.title, job.posted_at, pj.years_min, pj.years_max
                )
            if reason:
                result["dropped"].append({"title": job.title, "company": job.company, "reason": reason})
                continue
            existing = ctx.store.find_job(job.dedupe_key)
            if existing:
                self._merge(ctx, existing, job)
                result["merged"].append(existing["id"])
                continue
            row = ctx.store.upsert_job(job)
            result["created"].append(row["id"])
            next_tasks.append(
                new_task(TaskType.SCORE, f"agent:{self.name}", job_id=row["id"], scan_id=scan_id)
            )

        return AgentResult(data=result, next_tasks=next_tasks)

    # ----------------------------------------------------------------------- helpers
    def _to_job(self, raw: RawPosting, pj: ParsedJob, ctx: AgentContext, several: bool) -> Job:
        # Only trust links that were really in the posting, and re-check them.
        allowed = set(raw.urls) | ({raw.source_url} if raw.source_url else set())
        apply_url = pj.apply_url if pj.apply_url in allowed else None
        if apply_url:
            cleared = safe_urls([apply_url], ctx, found_in=f"parse {raw.source.value}")
            apply_url = cleared[0] if cleared else None
        if (
            not apply_url
            and raw.source_url
            and raw.source.value in ("linkedin_job", "naukri", "iimjobs", "protocoljobs")
        ):
            apply_url = raw.source_url  # the posting page itself has the Apply button
        email = (
            pj.contact_email if pj.contact_email and pj.contact_email.lower() in raw.text.lower() else None
        )
        method = pj.apply_method
        if method == ApplyMethod.UNKNOWN:
            method = ApplyMethod.EMAIL if email else ApplyMethod.APPLY_LINK if apply_url else method
        posted = as_datetime(raw.posted_at) or (
            datetime(pj.posted_date.year, pj.posted_date.month, pj.posted_date.day, tzinfo=UTC)
            if pj.posted_date
            else datetime.now(UTC)
        )
        jd = (pj.description or raw.text) if several else raw.text
        return Job(
            dedupe_key=dedupe_key(pj.company, pj.title, pj.location, pj.remote),
            source=raw.source,
            source_url=raw.source_url,
            company=pj.company.strip(),
            title=pj.title.strip(),
            location=pj.location,
            remote=pj.remote,
            salary_text=pj.salary_text,
            posted_at=posted,
            apply_method=method,
            apply_url=apply_url,
            contact_email=email,
            poster_name=raw.poster_name,
            poster_profile_url=raw.poster_profile_url,
            jd_text=jd[:MAX_JD],
            summary=pj.summary,
            key_requirements=pj.key_requirements[:8],
        )

    @staticmethod
    def _job_from_hints(raw: RawPosting) -> Job:
        return Job(
            dedupe_key=dedupe_key(raw.company or "", raw.title or "", raw.location),
            source=raw.source,
            source_url=raw.source_url,
            company=raw.company or "",
            title=raw.title or "",
            location=raw.location,
            posted_at=raw.posted_at,
            apply_url=raw.source_url,
            apply_method=ApplyMethod.APPLY_LINK if raw.source_url else ApplyMethod.UNKNOWN,
            jd_text=raw.text[:MAX_JD],
        )

    def _merge(self, ctx: AgentContext, existing: dict, job: Job) -> None:
        fields = merge_fields(existing, job.model_dump(mode="json"))
        if fields:
            ctx.store.update_job(existing["id"], fields)


__all__ = ["ParsedJob", "ParsedPosting", "ParserAgent", "apply_url_rank", "extract"]
