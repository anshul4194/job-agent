"""Outreach agent. Drafts emails and LinkedIn messages, and finds referral contacts. Never sends anything. See README.md in this folder."""

from __future__ import annotations

from jobagent.agents.base import PlaceholderAgent
from jobagent.models import TaskType


class OutreachAgent(PlaceholderAgent):
    name = "outreach"
    handles = (
        TaskType.OUTREACH,
        TaskType.FIND_REFERRALS,
    )
    phase = 3
