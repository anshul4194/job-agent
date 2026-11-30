import jobagent.agents.safety_guard.guard as guard
import jobagent.agents.scout.agent as scout_agent
from jobagent.agents.base import NeedsUser
from jobagent.agents.scout.agent import ScoutAgent
from jobagent.agents.scout.sources.gmail import job_links, source_for
from jobagent.browser import BudgetExhausted
from jobagent.coordinator import Coordinator
from jobagent.db import new_task
from jobagent.gmail import html_to_text, message_content
from jobagent.models import JobSource, RawPosting, Task, TaskType


def posting(url: str, links: list[str] | None = None, source=JobSource.NAUKRI) -> RawPosting:
    return RawPosting(
        source=source, source_url=url, text=f"Product Manager at Acme {url}", urls=links or [url]
    )


def run_scan(ctx, monkeypatch, results: dict, sources: list[str]):
    """results: source name -> list of postings, or an exception to raise."""

    def fake_collect(source, scan):
        r = results[source.name]
        if isinstance(r, Exception):
            raise r
        return [p for p in r if scan.is_new(p.source_url)]

    monkeypatch.setattr(scout_agent, "collect_from", fake_collect)
    return ScoutAgent().run(Task(id="scan1", type=TaskType.SCAN, payload={"sources": sources}), ctx)


def test_scan_queues_parse_tasks_then_digest(pstore, ctx, monkeypatch):
    res = run_scan(
        ctx,
        monkeypatch,
        {
            "naukri": [
                posting("https://www.naukri.com/job-listings-a-1"),
                posting("https://www.naukri.com/job-listings-a-1"),
            ],
            "iimjobs": [posting("https://www.iimjobs.com/j/b-2", source=JobSource.IIMJOBS)],
        },
        ["naukri", "iimjobs"],
    )
    types = [t.type for t in res.next_tasks]
    assert types == [TaskType.PARSE, TaskType.PARSE, TaskType.DIGEST]  # duplicate dropped
    assert res.data["report"] == {"naukri": "2 new", "iimjobs": "1 new"}
    assert res.next_tasks[0].payload["scan_id"] == "scan1"
    assert pstore.recent_seen_urls() == {
        "https://www.naukri.com/job-listings-a-1",
        "https://www.iimjobs.com/j/b-2",
    }


def test_seen_postings_are_skipped_next_time(pstore, ctx, monkeypatch):
    p = posting("https://www.naukri.com/job-listings-a-1")
    run_scan(ctx, monkeypatch, {"naukri": [p]}, ["naukri"])
    res = run_scan(ctx, monkeypatch, {"naukri": [p]}, ["naukri"])
    assert [t.type for t in res.next_tasks] == [TaskType.DIGEST]


def test_bad_links_removed_and_logged(pstore, ctx, monkeypatch):
    p = posting(
        "https://www.linkedin.com/feed/update/urn:li:activity:9/",
        links=["https://linkedln.com/apply", "https://jobs.lever.co/acme/1", "mailto:hr@acme.com"],
        source=JobSource.LINKEDIN_POST,
    )
    res = run_scan(ctx, monkeypatch, {"linkedin_posts": [p]}, ["linkedin_posts"])
    sent = RawPosting(**res.next_tasks[0].payload["posting"])
    assert sent.urls == ["https://jobs.lever.co/acme/1"]
    assert res.data["links_blocked"] == 1
    sec = pstore.list_events("security")
    assert sec[0]["url"] == "https://linkedln.com/apply" and sec[0]["details"]["found_in"] == p.source_url


def test_linkedin_security_check_stops_linkedin_only(pstore, ctx, monkeypatch):
    sent = []
    monkeypatch.setattr(scout_agent.telegram, "send", lambda text: sent.append(text) or True)
    res = run_scan(
        ctx,
        monkeypatch,
        {
            "linkedin_posts": NeedsUser(
                "Security check on www.linkedin.com", url="https://www.linkedin.com/checkpoint/x"
            ),
            "linkedin_jobs": [posting("https://www.linkedin.com/jobs/view/1/")],
            "naukri": [posting("https://www.naukri.com/job-listings-a-1")],
        },
        ["linkedin_posts", "linkedin_jobs", "naukri"],
    )
    r = res.data["report"]
    assert r["linkedin_posts"].startswith("needs you")
    assert r["linkedin_jobs"].startswith("skipped")
    assert r["naukri"] == "1 new"
    stuck = pstore.list_events("stuck")
    assert stuck and stuck[0]["url"] == "https://www.linkedin.com/checkpoint/x"
    assert sent and "linkedin_posts" in sent[0]


def test_budget_and_errors_dont_stop_the_scan(pstore, ctx, monkeypatch):
    res = run_scan(
        ctx,
        monkeypatch,
        {
            "linkedin_jobs": BudgetExhausted("LinkedIn: 2 sessions already today (max 2)."),
            "gmail": RuntimeError("boom"),
            "naukri": [posting("https://www.naukri.com/job-listings-a-1")],
        },
        ["linkedin_jobs", "gmail", "naukri", "nope"],
    )
    r = res.data["report"]
    assert r["linkedin_jobs"].startswith("skipped: LinkedIn: 2 sessions")
    assert r["gmail"].startswith("error: RuntimeError")
    assert r["nope"] == "unknown source"
    assert r["naukri"] == "1 new"
    assert pstore.list_events("error")


def test_scan_through_coordinator_end_to_end(pstore, monkeypatch):
    """scan -> parse -> score -> digest, with every outside call faked."""
    import jobagent.agents.digest.agent as digest_agent
    import jobagent.agents.parser.agent as parser_agent
    import jobagent.agents.scorer.agent as scorer
    from jobagent.agents.parser.agent import ParsedJob, ParsedPosting
    from jobagent.agents.scorer.agent import Ratings

    monkeypatch.setattr(
        scout_agent,
        "collect_from",
        lambda source, scan: [posting("https://www.naukri.com/job-listings-pm-1")],
    )
    monkeypatch.setattr(
        parser_agent,
        "extract",
        lambda raw: ParsedPosting(
            is_hiring_post=True,
            jobs=[ParsedJob(company="Razorpay", title="Senior Product Manager", location="Mumbai")],
        ),
    )
    monkeypatch.setattr(
        scorer,
        "rate",
        lambda j, p, r: Ratings(role_fit=10, skills_domain=8, seniority=8, reason="Strong payments fit"),
    )
    sent = []
    monkeypatch.setattr(digest_agent.telegram, "send", lambda text: sent.append(text) or True)

    c = Coordinator(store=pstore, worker="t")
    pstore.enqueue(new_task(TaskType.SCAN, "test", sources=["naukri"]))
    for _ in range(10):
        if c.run_once() is None:
            break
    states = {t["type"]: t["state"] for t in pstore.tasks.values()}
    assert states == {"scan": "done", "parse": "done", "score": "done", "digest": "done"}, pstore.tasks
    job = pstore.list_jobs()[0]
    assert job["score"] is not None and job["company_tier"] == 2
    assert len(sent) == 1 and "Senior Product Manager" in sent[0] and "Razorpay" in sent[0]


# --------------------------------------------------------------------------- gmail helpers
def test_gmail_job_links_and_source():
    links = [
        "https://www.linkedin.com/comm/jobs/view/4012345678/?trackingId=abc",
        "https://www.linkedin.com/comm/psettings/email-unsubscribe?x=1",
        "https://www.naukri.com/job-listings-pm-acme-123",
        "https://www.linkedin.com/comm/feed/",
    ]
    assert job_links(links) == [
        "https://www.linkedin.com/jobs/view/4012345678/",
        "https://www.naukri.com/job-listings-pm-acme-123",
    ]
    assert source_for("Naukri <info@naukri.com>") == JobSource.NAUKRI
    assert source_for("LinkedIn Job Alerts <jobalerts-noreply@linkedin.com>") == JobSource.GMAIL


def test_gmail_message_content():
    import base64

    html = '<html><body><p>Senior PM &amp; Lead</p><a href="https://www.linkedin.com/comm/jobs/view/123456789/">View</a></body></html>'
    msg = {
        "payload": {
            "headers": [{"name": "Subject", "value": "5 new jobs"}, {"name": "From", "value": "LinkedIn"}],
            "mimeType": "multipart/alternative",
            "parts": [
                {"mimeType": "text/html", "body": {"data": base64.urlsafe_b64encode(html.encode()).decode()}}
            ],
        }
    }
    subject, sender, text, links = message_content(msg)
    assert subject == "5 new jobs" and "Senior PM & Lead" in text
    assert links == ["https://www.linkedin.com/comm/jobs/view/123456789/"]
    assert html_to_text("<style>x</style><b>Hi</b><br>there") == "Hi\nthere"


def test_guard_never_hits_network_in_tests():
    assert guard._safe_browsing([]) == set()


def test_naukri_cards_from_search_json():
    from jobagent.agents.scout.sources.boards import NaukriSource

    body = {
        "jobDetails": [
            {
                "title": "Senior Product Manager",
                "companyName": "Acme",
                "jdURL": "/job-listings-senior-product-manager-acme-bengaluru-8-to-12-years-301126000001?src=x",
                "placeholders": [
                    {"type": "experience", "label": "8-12 Yrs"},
                    {"type": "location", "label": "Bengaluru"},
                ],
                "jobDescription": "<p>Own the <b>payments</b> roadmap</p>",
                "tagsAndSkills": "Payments,SQL",
                "footerPlaceholderLabel": "1 Day Ago",
            },
            {"title": "", "jdURL": "/job-listings-x"},
        ]
    }
    cards = NaukriSource().cards_from_api([body, "not json", None])
    assert len(cards) == 1
    c = cards[0]
    assert (
        c.href
        == "https://www.naukri.com/job-listings-senior-product-manager-acme-bengaluru-8-to-12-years-301126000001"
    )
    assert (c.company, c.location) == ("Acme", "Bengaluru")
    assert "Own the payments roadmap" in " ".join(c.text.split()) and "Posted 1 Day Ago" in c.text
