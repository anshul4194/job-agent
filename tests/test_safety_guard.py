import pytest

import jobagent.agents.safety_guard.guard as guard
from jobagent.agents.base import AgentContext
from jobagent.config import get_settings
from jobagent.models import EventKind


def ctx(store):
    return AgentContext(store=store, settings=get_settings(), worker="test")


@pytest.mark.parametrize(
    "url",
    [
        "https://www.linkedin.com/jobs/view/4012345678/",
        "https://jobs.lever.co/acme/123",
        "https://boards.greenhouse.io/acme/jobs/1",
        "https://careers.tata.co.in/job/123",
        "https://www.cleverbridge.com/careers",  # contains "lever" but isn't a look-alike
        "https://acme.com/files/JD.pdf",
        "https://acme.com/files/JD.docx",
        "https://docs.google.com/forms/d/e/abc/viewform",
    ],
)
def test_good_links_pass(url):
    assert guard.shape_problem(url) is None


@pytest.mark.parametrize(
    ("url", "reason"),
    [
        ("http://acme.com/apply", "not HTTPS"),
        ("https://192.168.1.10/apply", "IP address"),
        ("https://3232235777/apply", "IP address"),
        ("https://linkedln.com/jobs", "looks like linkedin.com"),
        ("https://1inkedin.com/jobs", "looks like linkedin.com"),
        ("https://www.linkedin.com.jobs-apply.xyz/view", "looks like linkedin.com"),
        ("https://linkedin-careers.com/apply", "looks like linkedin.com"),
        ("https://linkedin.jobs/apply", "looks like linkedin.com"),
        ("https://naukrii.com/job", "looks like naukri.com"),
        ("https://xn--lnkedin-9ya.com/", "punycode"),
        ("https://acme.com/JD.exe", "file download"),
        ("https://acme.com/offer.docm", "file download"),
        ("https://acme.com/files.zip", "file download"),
        ("https://user@acme.com/apply", "user name"),
        ("javascript:alert(1)", "not a web link"),
    ],
)
def test_bad_links_blocked(url, reason):
    problem = guard.shape_problem(url)
    assert problem and reason in problem


def test_check_urls_logs_security_events(store):
    out = guard.check_urls(
        ["https://linkedln.com/x", "https://jobs.lever.co/a/1"], ctx(store), found_in="post 1"
    )
    assert not out["https://linkedln.com/x"].ok
    assert out["https://jobs.lever.co/a/1"].ok and out["https://jobs.lever.co/a/1"].known_good
    events = store.list_events(EventKind.SECURITY.value)
    assert len(events) == 1 and events[0]["details"]["found_in"] == "post 1"


def test_mailto_is_skipped_quietly(store):
    v = guard.check_urls(["mailto:hr@acme.com"], ctx(store))["mailto:hr@acme.com"]
    assert not v.ok and not store.list_events()


def test_short_links_are_expanded(monkeypatch, store):
    hops = {
        "https://bit.ly/abc": "https://lnkd.in/xyz",
        "https://lnkd.in/xyz": "https://jobs.lever.co/acme/9",
    }
    monkeypatch.setattr(guard, "_expand_once", lambda u: hops.get(u))
    v = guard.check_url("https://bit.ly/abc", ctx(store))
    assert v.ok and v.url == "https://jobs.lever.co/acme/9"


def test_short_link_to_bad_site_blocked(monkeypatch, store):
    monkeypatch.setattr(guard, "_expand_once", lambda u: "http://1.2.3.4/steal")
    v = guard.check_url("https://bit.ly/evil", ctx(store))
    assert not v.ok and "short link leads to a bad link" in v.reason


def test_safe_browsing_hit_blocked(monkeypatch, store):
    monkeypatch.setattr(guard, "_safe_browsing", lambda urls: {"https://evil-jobs.example/apply"})
    v = guard.check_url("https://evil-jobs.example/apply", ctx(store))
    assert not v.ok and "Safe Browsing" in v.reason


def test_safe_browsing_down_blocks_unknown_sites_only(monkeypatch, store):
    monkeypatch.setattr(guard, "_safe_browsing", lambda urls: None)
    monkeypatch.setattr(get_settings(), "safe_browsing_api_key", "k")
    out = guard.check_urls(
        ["https://acme-startup.io/jobs/1", "https://www.naukri.com/job-listings-x-1"], ctx(store)
    )
    assert not out["https://acme-startup.io/jobs/1"].ok
    assert out["https://www.naukri.com/job-listings-x-1"].ok
    assert "https://acme-startup.io/jobs/1" not in guard._cache  # retried next scan
