"""Scout sources, by the names used in the profile's `scout.sources` and `jobagent scout try <name>`."""

from jobagent.agents.scout.sources.base import ScanSession, Source
from jobagent.agents.scout.sources.boards import IimjobsSource, NaukriSource, ProtocolJobsSource
from jobagent.agents.scout.sources.gmail import GmailSource
from jobagent.agents.scout.sources.linkedin import LinkedInJobsSource, LinkedInPostsSource

SOURCES: dict[str, Source] = {
    s.name: s
    for s in (
        LinkedInPostsSource(),
        LinkedInJobsSource(),
        GmailSource(),
        NaukriSource(),
        IimjobsSource(),
        ProtocolJobsSource(),
    )
}

__all__ = ["SOURCES", "ScanSession", "Source"]
