"""What every Scout source gets and returns.

A source is a module with a `Source` subclass. `collect(scan)` returns RawPostings.
It must:
    - load pages only through `scan.browser().goto(...)` (Safety guard + budget + checks)
    - skip anything in `scan.known_urls` (already a job, or seen in an earlier scan)
    - raise SecurityCheck / SignInNeeded / BudgetExhausted rather than push on
"""

from __future__ import annotations

from contextlib import ExitStack
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, ClassVar

from jobagent.models import Profile, RawPosting

if TYPE_CHECKING:
    from jobagent.agents.base import AgentContext
    from jobagent.browser import AgentBrowser, LinkedInBudget


@dataclass
class ScanSession:
    ctx: AgentContext
    profile: Profile
    known_urls: set[str] = field(default_factory=set)
    _stack: ExitStack = field(default_factory=ExitStack)
    _browser: AgentBrowser | None = None
    _budget: LinkedInBudget | None = None

    def budget(self) -> LinkedInBudget:
        if self._budget is None:
            from jobagent.browser import LinkedInBudget

            sc = self.profile.scout
            self._budget = LinkedInBudget(
                sc.linkedin_max_sessions_per_day, sc.linkedin_max_page_views_per_day
            )
        return self._budget

    def browser(self) -> AgentBrowser:
        """Opened on first use, so a Gmail-only scan never starts Chrome."""
        if self._browser is None:
            from jobagent.browser import open_browser

            self._browser = self._stack.enter_context(open_browser(self.ctx, self.budget()))
        return self._browser

    def close(self) -> None:
        self._stack.close()
        self._browser = None

    def is_new(self, url: str | None) -> bool:
        return not url or url not in self.known_urls


class Source:
    name: ClassVar[str] = "source"
    linkedin: ClassVar[bool] = False  # uses the LinkedIn budget; skipped after a LinkedIn security check

    def collect(self, scan: ScanSession) -> list[RawPosting]:  # pragma: no cover - interface
        raise NotImplementedError
