"""Typed data shared by every agent.

Every structure that crosses an agent boundary (the database, YAML files, LLM
output) is a pydantic model defined here, so a bad value fails loudly at the
edge instead of deep inside an agent.

Sections:
    Resume      - the master resume and its tailored copies (rendered to PDF)
    Profile     - personal details, job preferences and the application answer bank
    Job         - one job posting as stored in the `jobs` table
    Task        - one unit of work in the `tasks` queue
    Event       - a log line in the `events` table (stuck actions, security, errors)
"""

from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import Any

from pydantic import BaseModel, Field, field_validator


# --------------------------------------------------------------------------- #
# Resume
# --------------------------------------------------------------------------- #
class ContactItem(BaseModel):
    """One item on the contact line under the name, e.g. a phone number."""

    text: str
    url: str | None = None  # makes the item a clickable link in the PDF
    accent: bool = False  # draw in the accent colour (used for the LinkedIn link)


class BulletGroup(BaseModel):
    """A run of bullets, optionally under an italic sub-heading."""

    heading: str | None = None
    bullets: list[str]


class Role(BaseModel):
    title: str
    dates: str
    groups: list[BulletGroup]


class Experience(BaseModel):
    company: str
    location: str
    roles: list[Role]


class SkillLine(BaseModel):
    label: str
    items: list[str]


class EducationItem(BaseModel):
    """`bold` is printed in bold, then `rest` after a comma (or alone if no bold)."""

    bold: str | None = None
    rest: str


class Resume(BaseModel):
    """The full resume. Tailoring edits the text in here, never the layout."""

    name: str
    contact: list[ContactItem]
    summary: str
    experience: list[Experience]
    skills: list[SkillLine]
    education: list[EducationItem]
    # Written into the PDF's metadata (File > Properties). Tailoring sets the subject.
    pdf_title: str = "Resume"
    pdf_subject: str = ""

    def all_bullets(self) -> list[str]:
        return [b for e in self.experience for r in e.roles for g in r.groups for b in g.bullets]


# --------------------------------------------------------------------------- #
# Profile: preferences + answer bank
# --------------------------------------------------------------------------- #
class Personal(BaseModel):
    first_name: str
    last_name: str
    email: str
    phone: str
    linkedin_url: str
    city: str
    state: str
    country: str = "India"
    portfolio_url: str | None = None
    file_prefix: str = Field(
        "Anshul_Kandari_PM",
        description="Tailored PDFs are named <file_prefix>_<Company>.pdf",
    )


class Preferences(BaseModel):
    target_titles: list[str]
    min_years_required: int = 0
    max_years_required: int = 15
    locations_india: list[str]
    locations_abroad: list[str]
    remote_ok: bool = True
    min_salary_inr_lpa: float | None = None
    abroad_salary_note: str = "market rate"
    prefer_top_tier: bool = True
    exclude_companies: list[str] = []
    exclude_keywords: list[str] = []
    max_job_age_days: int = 14
    daily_min_new_jobs: int = 10


class ScoreWeights(BaseModel):
    """Points out of 100 for each scoring factor. Must add up to 100."""

    role_fit: int = 35
    skills_domain: int = 25
    seniority: int = 15
    location: int = 10
    company_tier: int = 10
    freshness: int = 5

    def total(self) -> int:
        return sum(self.model_dump().values())


class ScoutSettings(BaseModel):
    """Where and how much the Scout looks. Every field has a safe default."""

    sources: list[str] = ["linkedin_posts", "linkedin_jobs", "gmail", "naukri", "iimjobs", "protocoljobs"]
    # LinkedIn job search: one search per (title, location) pair, last 24 hours.
    linkedin_job_locations: list[str] = ["India"]
    linkedin_jobs_per_search: int = 8  # cards opened per search (clicks, not page views)
    # LinkedIn post search (content search sorted by date).
    linkedin_post_queries: list[str] = ["hiring product manager", "hiring senior product manager"]
    linkedin_post_scrolls: int = 6
    linkedin_max_sessions_per_day: int = 2
    linkedin_max_page_views_per_day: int = 60
    # Job boards: saved search URLs. Empty = a sensible default search per target title.
    naukri_search_urls: list[str] = []
    iimjobs_search_urls: list[str] = []
    protocoljobs_url: str = "https://protocoljobs.ai/"
    board_details_per_source: int = 15  # detail pages opened per job board per scan
    gmail_query: str = (
        "newer_than:2d (from:jobalerts-noreply@linkedin.com OR from:jobs-noreply@linkedin.com "
        "OR from:naukri.com OR from:iimjobs.com OR subject:(job alert))"
    )
    gmail_max_messages: int = 25


class Answer(BaseModel):
    """One reusable answer for application forms.

    `value` None means "not known yet": the Applicator must stop and ask,
    never guess. `match` holds phrases that identify the question on a form.
    """

    key: str
    question: str
    value: str | None = None
    match: list[str] = []
    notes: str | None = None

    @field_validator("value", mode="before")
    @classmethod
    def _as_text(cls, v: Any) -> Any:
        """YAML reads unquoted Yes/No as booleans and 60 as a number."""
        if isinstance(v, bool):
            return "Yes" if v else "No"
        if isinstance(v, int | float):
            return str(v)
        return v


class Profile(BaseModel):
    personal: Personal
    preferences: Preferences
    score_weights: ScoreWeights = ScoreWeights()
    scout: ScoutSettings = ScoutSettings()
    answers: list[Answer] = []

    def answer(self, key: str) -> str | None:
        for a in self.answers:
            if a.key == key:
                return a.value
        return None

    def missing_answers(self) -> list[Answer]:
        return [a for a in self.answers if a.value in (None, "")]


# --------------------------------------------------------------------------- #
# Jobs, tasks, events
# --------------------------------------------------------------------------- #
class JobStatus(str, Enum):
    NEW = "New"
    SHORTLISTED = "Shortlisted"
    RESUME_READY = "Resume ready"
    APPLYING = "Applying"
    NEEDS_YOU = "Needs you"
    READY_TO_SUBMIT = "Ready to submit"
    APPLIED = "Applied"
    OUTREACH_DRAFTED = "Outreach drafted"
    HR_CALL = "HR call"
    INTERVIEWING = "Interviewing"
    OFFER = "Offer"
    REJECTED = "Rejected"
    SKIPPED = "Skipped"


class JobSource(str, Enum):
    LINKEDIN_POST = "linkedin_post"
    LINKEDIN_JOB = "linkedin_job"
    GMAIL = "gmail"
    NAUKRI = "naukri"
    IIMJOBS = "iimjobs"
    PROTOCOL = "protocoljobs"
    MANUAL = "manual"


class ApplyMethod(str, Enum):
    APPLY_LINK = "apply_link"  # a normal application page
    EMAIL = "email"  # post says "send your resume to x@y.com"
    DM = "dm"  # post says "DM me"
    UNKNOWN = "unknown"


class Job(BaseModel):
    id: str | None = None
    dedupe_key: str
    source: JobSource
    source_url: str | None = None
    company: str
    title: str
    location: str | None = None
    remote: bool | None = None
    salary_text: str | None = None
    posted_at: datetime | None = None
    apply_method: ApplyMethod = ApplyMethod.UNKNOWN
    apply_url: str | None = None
    contact_email: str | None = None
    poster_name: str | None = None
    poster_profile_url: str | None = None
    jd_text: str | None = None
    summary: str | None = None
    key_requirements: list[str] = []
    score: int | None = None
    score_reason: str | None = None
    company_tier: int | None = None
    status: JobStatus = JobStatus.NEW
    resume_path: str | None = None
    cover_letter_path: str | None = None
    notes: str | None = None


class RawPosting(BaseModel):
    """What the Scout found, before parsing. Travels in a `parse` task's payload.

    `text` is everything readable about the posting (a feed post, a job card plus
    its description, or an alert email). One RawPosting may hold several jobs
    (an alert email); the Parser splits them.
    """

    source: JobSource
    source_url: str | None = None
    text: str
    urls: list[str] = []  # links found in the posting, already cleared by the Safety guard
    posted_at: datetime | None = None
    poster_name: str | None = None
    poster_profile_url: str | None = None
    # Hints the page gave directly (card fields). The Parser trusts the LLM over these.
    company: str | None = None
    title: str | None = None
    location: str | None = None


class TaskType(str, Enum):
    """Every kind of work an agent can be asked to do.

    The coordinator routes each type to the agent that registered for it
    (see `jobagent.agents.registry`).
    """

    PING = "ping"  # health check, phase 1
    RENDER_RESUME = "render_resume"  # render the master resume, phase 1
    SCAN = "scan"  # phase 2
    PARSE = "parse"  # phase 2
    SCORE = "score"  # phase 2
    DIGEST = "digest"  # phase 2, Telegram summary after a scan
    TAILOR = "tailor"  # phase 3
    COVER_LETTER = "cover_letter"  # phase 3
    OUTREACH = "outreach"  # phase 3
    FIND_REFERRALS = "find_referrals"  # phase 3
    APPLY = "apply"  # phase 4
    SUBMIT = "submit"  # phase 4, only after you approve
    TRACK = "track"  # phase 4


class TaskState(str, Enum):
    QUEUED = "queued"
    RUNNING = "running"
    DONE = "done"
    FAILED = "failed"
    NEEDS_USER = "needs_user"  # blocked on you: CAPTCHA, unknown field, login


class Task(BaseModel):
    id: str | None = None
    type: TaskType
    state: TaskState = TaskState.QUEUED
    job_id: str | None = None
    payload: dict[str, Any] = {}
    result: dict[str, Any] = {}
    error: str | None = None
    attempts: int = 0
    requested_by: str = "system"  # "dashboard", "telegram", "schedule", "agent:<name>"
    created_at: datetime | None = None


class EventKind(str, Enum):
    INFO = "info"
    STUCK = "stuck"  # an agent stopped and needs you; used to improve the app
    SECURITY = "security"  # a suspicious link or file was skipped
    ERROR = "error"


class Event(BaseModel):
    kind: EventKind
    agent: str
    message: str
    job_id: str | None = None
    task_id: str | None = None
    url: str | None = None
    details: dict[str, Any] = {}
    screenshot_path: str | None = None
