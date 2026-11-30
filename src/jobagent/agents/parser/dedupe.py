"""Pure helpers for the Parser: dedupe keys, hard filters, merging two sightings of a job.

No network, no LLM: everything here is unit-tested directly.
"""

from __future__ import annotations

import re
from datetime import UTC, datetime, timedelta
from urllib.parse import urlparse

from jobagent.agents.safety_guard.guard import registrable_domain
from jobagent.models import Preferences
from jobagent.profile_store import _norm as norm_company

CITY_ALIASES = {
    "bangalore": "bengaluru",
    "gurgaon": "gurugram",
    "bombay": "mumbai",
    "navi mumbai": "mumbai",
    "thane": "mumbai",
    "new delhi": "delhi",
    "delhi ncr": "delhi",
    "ncr": "delhi",
    "greater noida": "noida",
    "madras": "chennai",
    "calcutta": "kolkata",
    "secunderabad": "hyderabad",
}
_TITLE_WORDS = {
    "sr": "senior",
    "snr": "senior",
    "jr": "junior",
    "mgr": "manager",
    "pm": "product manager",
    "tpm": "technical product manager",
    "gpm": "group product manager",
    "ii": "2",
    "iii": "3",
}
_TITLE_NOISE = re.compile(r"\b(hiring|urgent|immediate joiner[s]?|remote|hybrid|onsite|on-site|wfh|job)\b")

# Where an apply link points, best first. A company's own ATS page beats a job board.
BOARD_DOMAINS = {"naukri.com", "iimjobs.com", "hirist.tech", "protocoljobs.ai", "instahyre.com"}


def norm_title(title: str) -> str:
    t = title.lower()
    t = re.sub(r"\(.*?\)|\[.*?\]", " ", t)  # "(Remote)", "[Payments]"
    t = _TITLE_NOISE.sub(" ", t)
    words = re.findall(r"[a-z0-9]+", t)
    return " ".join(_TITLE_WORDS.get(w, w) for w in words)


def norm_city(location: str | None, remote: bool | None = None) -> str:
    if not location:
        return "remote" if remote else ""
    first = re.split(r"[,/|;(]| or | and ", location.lower())[0].strip()
    first = re.sub(r"\s+", " ", first)
    if first in ("remote", "anywhere", "work from home", "wfh"):
        return "remote"
    return CITY_ALIASES.get(first, first)


def dedupe_key(company: str, title: str, location: str | None, remote: bool | None = None) -> str:
    return "|".join([norm_company(company), norm_title(title).replace(" ", ""), norm_city(location, remote)])


def apply_url_rank(url: str | None) -> int:
    """3 = company or ATS page, 2 = LinkedIn job page, 1 = job board, 0 = none."""
    if not url:
        return 0
    domain = registrable_domain(urlparse(url).hostname or "")
    if domain == "linkedin.com":
        return 2 if "/jobs/" in url else 1
    if domain in BOARD_DOMAINS:
        return 1
    return 3


def drop_reason(
    prefs: Preferences,
    company: str,
    title: str,
    posted_at: datetime | None,
    years_min: int | None,
    years_max: int | None,
    now: datetime | None = None,
) -> str | None:
    """Why this job breaks a hard filter in your preferences, or None if it's fine."""
    now = now or datetime.now(UTC)
    c = norm_company(company)
    for ex in prefs.exclude_companies:
        if norm_company(ex) and norm_company(ex) == c:
            return f"excluded company ({ex})"
    for kw in prefs.exclude_keywords:
        if re.search(rf"\b{re.escape(kw.lower())}\b", title.lower()):
            return f"excluded keyword in title ({kw})"
    if posted_at and now - posted_at > timedelta(days=prefs.max_job_age_days):
        return f"older than {prefs.max_job_age_days} days"
    if years_min is not None and years_min > prefs.max_years_required:
        return f"needs {years_min}+ years (your max is {prefs.max_years_required})"
    if years_max is not None and years_max < prefs.min_years_required:
        return f"for up to {years_max} years (your min is {prefs.min_years_required})"
    return None


MERGE_FILL = (
    "location",
    "remote",
    "salary_text",
    "contact_email",
    "poster_name",
    "poster_profile_url",
    "summary",
    "key_requirements",
)


def merge_fields(existing: dict, new: dict) -> dict:
    """Fields to update on an existing job after a second sighting.

    Keeps the best apply link, fills blanks, keeps the longest description and the
    earliest posted date. Never touches status, score, notes or documents.
    """
    out: dict = {}
    if apply_url_rank(new.get("apply_url")) > apply_url_rank(existing.get("apply_url")):
        out["apply_url"] = new["apply_url"]
        out["apply_method"] = new.get("apply_method") or existing.get("apply_method")
    for f in MERGE_FILL:
        if not existing.get(f) and new.get(f):
            out[f] = new[f]
    if len(new.get("jd_text") or "") > len(existing.get("jd_text") or ""):
        out["jd_text"] = new["jd_text"]
    old_p, new_p = as_datetime(existing.get("posted_at")), as_datetime(new.get("posted_at"))
    if new_p and (not old_p or new_p < old_p):
        out["posted_at"] = new_p
    return out


def as_datetime(v: datetime | str | None) -> datetime | None:
    """Database rows hold ISO strings, models hold datetimes. Always UTC-aware."""
    if v is None or v == "":
        return None
    if isinstance(v, str):
        v = datetime.fromisoformat(v.replace("Z", "+00:00"))
    return v if v.tzinfo else v.replace(tzinfo=UTC)
