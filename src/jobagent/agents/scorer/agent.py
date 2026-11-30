"""Scorer agent. Scores a job 0 to 100 against your profile and writes a one-line reason.

Task: `score` with job_id. Writes score, score_reason and company_tier on the job.
Result: {"score": 78, "points": {"role_fit": 30, ...}, "ratings": {...}}

Six parts, weights from your profile's `score_weights`:
    role_fit, skills_domain, seniority   Gemini rates each 0-10 with a fixed rubric
    location, company_tier, freshness    plain rules, no model

See README.md in this folder.
"""

from __future__ import annotations

from datetime import UTC, datetime

from pydantic import BaseModel, Field

from jobagent import llm
from jobagent.agents.base import Agent, AgentContext, AgentResult
from jobagent.agents.parser.dedupe import CITY_ALIASES, as_datetime, norm_city
from jobagent.models import Job, Preferences, Profile, Resume, ScoreWeights, Task, TaskType
from jobagent.profile_store import CompanyTier, company_tier, current_companies, current_profile_and_resume

TIER_SHARE = {1: 1.0, 2: 0.7, 3: 0.4, None: 0.2}  # 10 / 7 / 4 / 2 points at weight 10
INDIA_WORDS = ("india", *CITY_ALIASES.keys(), *CITY_ALIASES.values(), "chennai", "kolkata", "ahmedabad")


# --------------------------------------------------------------------------- rule-based parts
def location_share(job: Job, prefs: Preferences) -> tuple[float, str]:
    """Share of the location weight (0-1) and a short label."""
    loc = (job.location or "").lower()
    if job.remote and prefs.remote_ok:
        return 1.0, "remote"
    if not loc:
        return 0.5, "location unknown"
    city = norm_city(job.location)
    wanted = {norm_city(c) for c in prefs.locations_india}
    if city in wanted or any(norm_city(c) in loc for c in prefs.locations_india):
        return 1.0, job.location or city
    for country in prefs.locations_abroad:
        if country.lower() in loc:
            return 1.0, job.location or country
    if any(w in loc for w in INDIA_WORDS):
        return 0.3, f"{job.location} (not a preferred city)"
    return 0.0, f"{job.location} (not a preferred place)"


def freshness_share(posted_at: datetime | None, now: datetime | None = None) -> float:
    """Posted today = 1.0, then minus 0.2 for every 2 days (5 points, minus 1 per 2 days)."""
    if not posted_at:
        return 0.6
    days = max(0, ((now or datetime.now(UTC)) - posted_at).days)
    return max(0.0, (5 - days // 2) / 5)


def rule_points(
    job: Job, profile: Profile, tiers: list[CompanyTier], now: datetime | None = None
) -> tuple[dict[str, int], dict]:
    w = profile.score_weights
    tier = company_tier(job.company, tiers)
    loc_share, loc_label = location_share(job, profile.preferences)
    points = {
        "location": round(w.location * loc_share),
        "company_tier": round(w.company_tier * TIER_SHARE[tier]),
        "freshness": round(w.freshness * freshness_share(job.posted_at, now)),
    }
    return points, {"tier": tier, "location": loc_label}


# --------------------------------------------------------------------------- model-rated parts
class Ratings(BaseModel):
    role_fit: int = Field(ge=0, le=10)
    skills_domain: int = Field(ge=0, le=10)
    seniority: int = Field(ge=0, le=10)
    reason: str = Field(max_length=300)


SYSTEM = "You rate how well a job fits a candidate, strictly by the rubric. Reply with JSON only."

PROMPT = """Rate this job for the candidate. Integers 0-10.

RUBRIC
role_fit:      10 = a product management role matching one of the target titles; 7 = product role with a
               different focus (product owner, product lead, platform PM); 4 = partly product (program or
               project manager with product scope); 0 = not product management.
skills_domain: 10 = most key requirements and the domain appear in the resume; 5 = about half; 0 = none.
               Judge only from the resume text, don't assume skills it doesn't show.
seniority:     10 = level fits the candidate's experience (see summary); 6 = one level off;
               2 = clearly too junior or too senior.
reason:        one line, under 140 characters, the main reason for the fit or misfit. No score numbers.

Return {{"role_fit": n, "skills_domain": n, "seniority": n, "reason": "..."}}

CANDIDATE
Target titles: {titles}
Summary: {summary}
Roles: {roles}
Skills: {skills}
Resume bullets:
{bullets}

JOB
{title} at {company} ({location})
Requirements: {requirements}
Summary: {job_summary}
Description:
{jd}"""


def rate(job: Job, profile: Profile, resume: Resume) -> Ratings:
    """One Gemini call. Tests monkeypatch this function."""
    roles = "; ".join(f"{r.title}, {e.company} ({r.dates})" for e in resume.experience for r in e.roles)
    prompt = PROMPT.format(
        titles=", ".join(profile.preferences.target_titles),
        summary=resume.summary,
        roles=roles,
        skills="; ".join(f"{s.label}: {', '.join(s.items)}" for s in resume.skills),
        bullets="\n".join(f"- {b}" for b in resume.all_bullets())[:6000],
        title=job.title,
        company=job.company,
        location=job.location or "location not given",
        requirements="; ".join(job.key_requirements) or "not listed",
        job_summary=job.summary or "",
        jd=(job.jd_text or "")[:6000],
    )
    return llm.gemini_json(prompt, Ratings, system=SYSTEM)


def model_points(r: Ratings, w: ScoreWeights) -> dict[str, int]:
    return {
        "role_fit": round(w.role_fit * r.role_fit / 10),
        "skills_domain": round(w.skills_domain * r.skills_domain / 10),
        "seniority": round(w.seniority * r.seniority / 10),
    }


SHORT = {
    "role_fit": "role",
    "skills_domain": "skills",
    "seniority": "level",
    "location": "place",
    "company_tier": "tier",
    "freshness": "fresh",
}


def build_reason(ratings: Ratings, points: dict[str, int], info: dict) -> str:
    tier = f"tier {info['tier']}" if info["tier"] else "unlisted company"
    parts = " ".join(f"{SHORT[k]} {v}" for k, v in points.items())
    return f"{ratings.reason.rstrip('.')}. {info['location']}, {tier}. ({parts})"


# --------------------------------------------------------------------------- agent
class ScorerAgent(Agent):
    name = "scorer"
    handles = (TaskType.SCORE,)
    phase = 2

    def run(self, task: Task, ctx: AgentContext) -> AgentResult:
        row = ctx.store.get_job(task.job_id) if task.job_id else None
        if not row:
            return AgentResult(data={"skipped": "job not found"})
        job = Job(**{k: v for k, v in row.items() if k in Job.model_fields})
        job.posted_at = as_datetime(row.get("posted_at"))
        profile, resume = current_profile_and_resume(ctx.store)
        tiers = current_companies(ctx.store)

        ratings = rate(job, profile, resume)
        points = model_points(ratings, profile.score_weights)
        rule, info = rule_points(job, profile, tiers)
        points.update(rule)
        score = max(0, min(100, sum(points.values())))
        ctx.store.update_job(
            row["id"],
            {
                "score": score,
                "score_reason": build_reason(ratings, points, info),
                "company_tier": info["tier"],
            },
        )
        return AgentResult(data={"score": score, "points": points, "ratings": ratings.model_dump()})
