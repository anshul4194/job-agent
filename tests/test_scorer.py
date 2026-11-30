from datetime import UTC, datetime, timedelta

from samples import sample_profile

import jobagent.agents.scorer.agent as scorer
from jobagent.agents.scorer.agent import Ratings, ScorerAgent, freshness_share, location_share, rule_points
from jobagent.models import Job, Profile, Task, TaskType
from jobagent.profile_store import CompanyTier

NOW = datetime(2026, 11, 30, tzinfo=UTC)
PROFILE = Profile(**sample_profile())


def job(**kw) -> Job:
    return Job(**{"dedupe_key": "k", "source": "manual", "company": "Acme", "title": "PM", **kw})


def test_location_share():
    prefs = PROFILE.preferences
    assert location_share(job(location="Bangalore, Karnataka"), prefs)[0] == 1.0
    assert location_share(job(location="Singapore"), prefs)[0] == 1.0
    assert location_share(job(location="Pune, India"), prefs)[0] == 0.3
    assert location_share(job(location="Berlin, Germany"), prefs)[0] == 0.0
    assert location_share(job(remote=True, location="Anywhere"), prefs)[0] == 1.0
    assert location_share(job(), prefs)[0] == 0.5


def test_freshness_share():
    assert freshness_share(NOW, NOW) == 1.0
    assert freshness_share(NOW - timedelta(days=3), NOW) == 0.8
    assert freshness_share(NOW - timedelta(days=12), NOW) == 0.0
    assert freshness_share(None, NOW) == 0.6


def test_rule_points_use_weights_and_tiers():
    tiers = [CompanyTier(name="Google", tier=1), CompanyTier(name="Razorpay", tier=2)]
    pts, info = rule_points(
        job(company="Google India Pvt Ltd", location="Mumbai", posted_at=NOW), PROFILE, tiers, NOW
    )
    assert pts == {"location": 10, "company_tier": 10, "freshness": 5} and info["tier"] == 1
    pts, info = rule_points(
        job(company="Tiny Startup", location="Mumbai", posted_at=NOW), PROFILE, tiers, NOW
    )
    assert pts["company_tier"] == 2 and info["tier"] is None


def test_score_task_writes_score_and_reason(pstore, ctx, monkeypatch):
    monkeypatch.setattr(
        scorer,
        "rate",
        lambda j, p, r: Ratings(
            role_fit=9, skills_domain=8, seniority=10, reason="Payments PM, close match."
        ),
    )
    row = pstore.upsert_job(
        job(company="Razorpay", title="Senior PM", location="Bengaluru", posted_at=datetime.now(UTC))
    )
    res = ScorerAgent().run(Task(type=TaskType.SCORE, job_id=row["id"]), ctx)
    # 35 * 0.9 = 31.5 -> 32, 25 * 0.8 = 20, 15, location 10, tier 2 -> 7, fresh 5
    assert res.data["points"] == {
        "role_fit": 32, "skills_domain": 20, "seniority": 15, "location": 10, "company_tier": 7, "freshness": 5,
    }  # fmt: skip
    saved = pstore.get_job(row["id"])
    assert saved["score"] == 89 and saved["company_tier"] == 2
    assert saved["score_reason"].startswith("Payments PM, close match. Bengaluru, tier 2.")
    assert "(role 32 skills 20 level 15 place 10 tier 7 fresh 5)" in saved["score_reason"]


def test_score_missing_job(pstore, ctx):
    assert ScorerAgent().run(Task(type=TaskType.SCORE, job_id="nope"), ctx).data == {
        "skipped": "job not found"
    }
