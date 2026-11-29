"""Load and validate your profile, master resume and company tier list.

Two homes for the same data:
    - Local YAML files in `private/` (your editable seed, git-ignored)
    - The `profile` and `company_tiers` tables in Supabase (what the dashboard
      and the agents read at run time)

`jobagent profile push` copies local YAML up to Supabase; `jobagent profile pull`
copies the Supabase version back down (for example after editing on your phone).
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel

from jobagent.config import COMPANIES_PATH, MASTER_RESUME_PATH, PROFILE_PATH
from jobagent.models import Profile, Resume


class CompanyTier(BaseModel):
    name: str
    tier: int  # 1 = top tier, 2 = strong, 3 = good
    aliases: list[str] = []


def read_yaml(path: Path) -> Any:
    with open(path, encoding="utf-8") as f:
        return yaml.safe_load(f)


def write_yaml(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        yaml.safe_dump(data, f, sort_keys=False, allow_unicode=True, width=110)


def load_profile(path: Path = PROFILE_PATH) -> Profile:
    return Profile(**read_yaml(path))


def load_master_resume(path: Path = MASTER_RESUME_PATH) -> Resume:
    return Resume(**read_yaml(path))


def load_companies(path: Path = COMPANIES_PATH) -> list[CompanyTier]:
    data = read_yaml(path) or {}
    out: list[CompanyTier] = []
    for tier_key, names in data.items():
        tier = int(str(tier_key).replace("tier_", ""))
        for entry in names or []:
            if isinstance(entry, str):
                out.append(CompanyTier(name=entry, tier=tier))
            else:
                out.append(CompanyTier(name=entry["name"], tier=tier, aliases=entry.get("aliases", [])))
    return out


def _norm(name: str) -> str:
    name = name.lower()
    name = re.sub(r"\b(pvt|private|ltd|limited|inc|llc|llp|corp|corporation|technologies|india)\b", " ", name)
    return re.sub(r"[^a-z0-9]+", "", name)


def company_tier(company: str, tiers: list[CompanyTier]) -> int | None:
    """Return the tier (1-3) of a company name, or None when it isn't listed."""
    key = _norm(company)
    if not key:
        return None
    for t in tiers:
        if key in {_norm(t.name), *(_norm(a) for a in t.aliases)}:
            return t.tier
    return None
