"""Gmail job alert emails (LinkedIn, Naukri, iimjobs and others), read-only.

One alert email becomes one RawPosting; the Parser splits it into jobs. Only
job-looking links are kept (not unsubscribe or settings links), and tracking
links to LinkedIn jobs are reduced to the clean /jobs/view/<id>/ form.
"""

from __future__ import annotations

import re
from datetime import UTC, datetime

from jobagent.agents.base import NeedsUser
from jobagent.agents.scout.sources.base import ScanSession, Source
from jobagent.models import JobSource, RawPosting

JOB_LINK = re.compile(r"/jobs/view/|/job-listings-|iimjobs\.com/j/|/job/|/jobs?/|careers|apply", re.I)
NOT_JOB = re.compile(
    r"unsubscribe|settings|preferences|privacy|help|/feed|/notifications|/mynetwork|/psettings", re.I
)
LINKEDIN_JOB = re.compile(r"linkedin\.com/(?:comm/)?jobs/view/(?:[^/?]*-)?(\d{6,})")


def fetch_messages(query: str, limit: int) -> list[dict]:
    """Gmail API calls. Tests monkeypatch this."""
    from jobagent import gmail

    try:
        svc = gmail.service()
    except gmail.GmailNotAuthorized as e:
        raise NeedsUser(str(e)) from e
    ids = svc.users().messages().list(userId="me", q=query, maxResults=limit).execute().get("messages", [])
    return [svc.users().messages().get(userId="me", id=m["id"], format="full").execute() for m in ids]


def job_links(links: list[str]) -> list[str]:
    out = []
    for link in links:
        m = LINKEDIN_JOB.search(link)
        if m:
            out.append(f"https://www.linkedin.com/jobs/view/{m.group(1)}/")
        elif JOB_LINK.search(link) and not NOT_JOB.search(link):
            out.append(link)
    return list(dict.fromkeys(out))[:40]


def source_for(sender: str) -> JobSource:
    s = sender.lower()
    if "naukri" in s:
        return JobSource.NAUKRI
    if "iimjobs" in s:
        return JobSource.IIMJOBS
    return JobSource.GMAIL


class GmailSource(Source):
    name = "gmail"

    def collect(self, scan: ScanSession) -> list[RawPosting]:
        from jobagent.gmail import message_content

        sc = scan.profile.scout
        postings = []
        for msg in fetch_messages(sc.gmail_query, sc.gmail_max_messages):
            url = f"https://mail.google.com/mail/u/0/#all/{msg['id']}"
            if not scan.is_new(url):
                continue
            subject, sender, text, links = message_content(msg)
            sent = datetime.fromtimestamp(int(msg.get("internalDate", 0)) / 1000, UTC)
            postings.append(
                RawPosting(
                    source=source_for(sender),
                    source_url=url,  # identifies the email; agents never open it
                    text=f"Subject: {subject}\nFrom: {sender}\n\n{text}"[:12_000],
                    urls=job_links(links),
                    posted_at=sent,
                )
            )
        return postings
