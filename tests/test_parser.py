from datetime import UTC, datetime, timedelta

import jobagent.agents.parser.agent as parser_agent
from jobagent.agents.parser.agent import ParsedJob, ParsedPosting, ParserAgent
from jobagent.agents.parser.dedupe import apply_url_rank, dedupe_key, drop_reason, merge_fields, norm_title
from jobagent.coordinator import Coordinator
from jobagent.db import new_task
from jobagent.models import Preferences, RawPosting, Task, TaskType

PREFS = Preferences(
    target_titles=["Product Manager"],
    locations_india=["Bengaluru"],
    locations_abroad=[],
    exclude_companies=["Bad Corp Pvt Ltd"],
    exclude_keywords=["intern", "APM"],
    min_years_required=3,
    max_years_required=10,
)


def test_dedupe_key_normalizes():
    a = dedupe_key("Razorpay Software Pvt. Ltd.", "Sr. Product Manager (Payments)", "Bangalore, Karnataka")
    b = dedupe_key("Razorpay Software", "Senior Product Manager", "Bengaluru")
    assert a == b
    assert dedupe_key("Acme", "PM", None, remote=True).endswith("|remote")
    assert norm_title("Hiring: Sr PM - Growth") == "senior product manager growth"


def test_drop_reasons():
    now = datetime(2026, 11, 30, tzinfo=UTC)
    assert (
        drop_reason(PREFS, "Bad Corp", "PM", None, None, None, now) == "excluded company (Bad Corp Pvt Ltd)"
    )
    assert "intern" in drop_reason(PREFS, "Acme", "Product Intern", None, None, None, now)
    assert "APM" in drop_reason(PREFS, "Acme", "APM, Growth", None, None, None, now)
    assert drop_reason(PREFS, "Acme", "Internal Tools PM", None, None, None, now) is None  # whole words only
    assert "older" in drop_reason(PREFS, "Acme", "PM", now - timedelta(days=20), None, None, now)
    assert "15+" in drop_reason(PREFS, "Acme", "VP Product", None, 15, None, now)
    assert "up to 2" in drop_reason(PREFS, "Acme", "PM", None, 0, 2, now)
    assert drop_reason(PREFS, "Acme", "Senior PM", now, 6, 10, now) is None


def test_merge_keeps_best_link_and_status():
    existing = {
        "apply_url": "https://www.naukri.com/job-listings-x-1",
        "status": "Shortlisted",
        "jd_text": "short",
        "posted_at": "2026-11-28T00:00:00+00:00",
        "salary_text": None,
    }
    new = {
        "apply_url": "https://jobs.lever.co/acme/1",
        "apply_method": "apply_link",
        "jd_text": "a much longer description",
        "posted_at": "2026-11-27T00:00:00+00:00",
        "salary_text": "40-60 LPA",
        "status": "New",
    }
    out = merge_fields(existing, new)
    assert out["apply_url"] == "https://jobs.lever.co/acme/1"
    assert out["jd_text"] == "a much longer description"
    assert out["salary_text"] == "40-60 LPA"
    assert out["posted_at"].day == 27
    assert "status" not in out
    assert apply_url_rank("https://www.linkedin.com/jobs/view/1/") == 2
    assert (
        merge_fields({"apply_url": "https://jobs.lever.co/a/1"}, {"apply_url": "https://www.naukri.com/x"})
        == {}
    )


def _raw(**kw) -> dict:
    base = {
        "source": "linkedin_post",
        "source_url": "https://www.linkedin.com/feed/update/urn:li:activity:1/",
        "text": "We are hiring a Senior PM for payments in Bengaluru. Apply: https://jobs.lever.co/acme/1 "
        "or mail jobs@acme.com",
        "urls": ["https://jobs.lever.co/acme/1"],
        "poster_name": "Asha",
    }
    return RawPosting(**{**base, **kw}).model_dump(mode="json")


def _fake(jobs, hiring=True):
    return lambda raw: ParsedPosting(is_hiring_post=hiring, jobs=jobs)


def _task(raw) -> Task:
    return Task(type=TaskType.PARSE, payload={"posting": raw})


def test_parse_creates_job_and_queues_score(pstore, monkeypatch):
    monkeypatch.setattr(
        parser_agent,
        "extract",
        _fake(
            [
                ParsedJob(
                    company="Acme",
                    title="Senior Product Manager",
                    location="Bengaluru, India",
                    apply_url="https://jobs.lever.co/acme/1",
                    contact_email="jobs@acme.com",
                    years_min=6,
                ),
                ParsedJob(company="Acme", title="Backend Engineer", product_role=False),
                ParsedJob(company="Acme", title="Product Intern"),
            ]
        ),
    )
    c = Coordinator(store=pstore, worker="t")
    row = pstore.enqueue(new_task(TaskType.PARSE, "t", posting=_raw(), scan_id="s1"))
    c.run_once()
    t = pstore.get_task(row["id"])
    assert t["state"] == "done", t["error"]
    assert len(t["result"]["created"]) == 1
    reasons = {d["reason"] for d in t["result"]["dropped"]}
    assert reasons == {"not a product role", "excluded keyword in title (intern)"}
    job = pstore.list_jobs()[0]
    assert job["apply_url"] == "https://jobs.lever.co/acme/1"
    assert job["contact_email"] == "jobs@acme.com" and job["poster_name"] == "Asha"
    score_tasks = [x for x in pstore.tasks.values() if x["type"] == "score"]
    assert len(score_tasks) == 1 and score_tasks[0]["job_id"] == job["id"]


def test_parse_ignores_invented_links_and_emails(pstore, ctx, monkeypatch):
    monkeypatch.setattr(
        parser_agent,
        "extract",
        _fake(
            [
                ParsedJob(
                    company="Acme",
                    title="Product Manager",
                    apply_url="https://made-up.example/apply",
                    contact_email="ceo@acme.com",
                )
            ]
        ),
    )
    ParserAgent().run(_task(_raw()), ctx)
    job = pstore.list_jobs()[0]
    assert job["apply_url"] is None and job["contact_email"] is None


def test_second_sighting_merges_without_llm(pstore, ctx, monkeypatch):
    calls = []

    def fake(raw):
        calls.append(raw)
        return ParsedPosting(
            is_hiring_post=True,
            jobs=[ParsedJob(company="Razorpay", title="Senior Product Manager", location="Bengaluru")],
        )

    monkeypatch.setattr(parser_agent, "extract", fake)
    ParserAgent().run(_task(_raw()), ctx)
    jid = pstore.list_jobs()[0]["id"]
    pstore.update_job(jid, {"status": "Shortlisted"})
    card = _raw(
        source="linkedin_job",
        source_url="https://www.linkedin.com/jobs/view/4000000001/",
        urls=["https://www.linkedin.com/jobs/view/4000000001/"],
        company="Razorpay",
        title="Sr. Product Manager",
        location="Bangalore",
        text="Senior Product Manager at Razorpay, a long full description of the job. " * 5,
    )
    res = ParserAgent().run(_task(card), ctx)
    assert len(calls) == 1 and res.data["merged"] == [jid] and not res.next_tasks
    job = pstore.get_job(jid)
    assert job["status"] == "Shortlisted"
    assert job["apply_url"] == "https://www.linkedin.com/jobs/view/4000000001/"


def test_not_a_hiring_post(pstore, ctx, monkeypatch):
    monkeypatch.setattr(parser_agent, "extract", _fake([], hiring=False))
    res = ParserAgent().run(_task(_raw()), ctx)
    assert res.data["dropped"][0]["reason"] == "not a job post" and not pstore.list_jobs()
