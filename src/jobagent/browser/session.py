"""Open the agents' Chrome and navigate safely.

`AgentBrowser.goto()` is the only way agents load a page. It
    1. asks the Safety guard to clear the URL (hard rule 5),
    2. charges LinkedIn's daily budget for linkedin.com pages,
    3. waits like a person would, and
    4. stops at once on a security check or sign-in wall (hard rule 7), with a screenshot.
"""

from __future__ import annotations

import logging
import re
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING
from urllib.parse import urlparse

from jobagent.agents.base import NeedsUser
from jobagent.agents.safety_guard.guard import check_url, registrable_domain
from jobagent.browser import human
from jobagent.browser.budget import LinkedInBudget
from jobagent.config import BROWSER_PROFILE_DIR, OUTPUT_DIR, get_settings

if TYPE_CHECKING:
    from jobagent.agents.base import AgentContext

log = logging.getLogger(__name__)

SCREENSHOT_DIR = OUTPUT_DIR / "screenshots"


class SecurityCheck(NeedsUser):
    """A CAPTCHA, checkpoint or "unusual activity" page. Browsing stops for that site."""


class SignInNeeded(NeedsUser):
    """The site wants you to sign in. Run `uv run jobagent browser login`."""


class BlockedLink(Exception):
    """The Safety guard refused this URL; nothing was opened."""


# URL fragments and page phrases that mean "a human must look at this".
CHALLENGE_URL = re.compile(r"/checkpoint/|/challenge|captcha|/authwall|/sorry/|cdn-cgi/challenge", re.I)
SIGNIN_URL = re.compile(r"linkedin\.com/(uas/)?login|linkedin\.com/signup|/nlogin/login", re.I)
CHALLENGE_TEXT = re.compile(
    r"let'?s do a quick security check|verify (that )?you'?re (a )?human|unusual activity|"
    r"are you a robot|complete the security check|press (and|&) hold|access denied|just a moment\.\.\.",
    re.I,
)
CHALLENGE_SELECTORS = "iframe[src*='captcha'], iframe[src*='challenges.cloudflare.com'], #captcha-internal"


def is_challenge(body_text: str, has_captcha_frame: bool) -> bool:
    """Pure rule behind `AgentBrowser.check`, unit-tested on its own."""
    if len(body_text) >= 2500:
        return False
    return has_captcha_frame or bool(CHALLENGE_TEXT.search(body_text))


def _is_linkedin(url: str) -> bool:
    return registrable_domain(urlparse(url).hostname or "") == "linkedin.com"


class AgentBrowser:
    def __init__(self, context, ctx: AgentContext | None, budget: LinkedInBudget | None = None):
        self.context = context
        self.page = context.pages[0] if context.pages else context.new_page()
        self.ctx = ctx
        self.budget = budget
        self.views = 0

    # ------------------------------------------------------------------ navigation
    def goto(self, url: str, found_in: str = "scout") -> str:
        """Load a page after the Safety guard clears it. Returns the URL actually opened."""
        verdict = check_url(url, self.ctx, found_in=found_in)
        if not verdict.ok:
            raise BlockedLink(f"{verdict.reason}: {url}")
        target = verdict.url
        if _is_linkedin(target):
            if self.budget is None:
                raise RuntimeError("LinkedIn page opened without a budget")
            self.budget.view()
        human.pause(1.0, 3.0)
        self.page.goto(target, wait_until="domcontentloaded", timeout=45_000)
        self.views += 1
        try:
            self.page.wait_for_load_state("networkidle", timeout=8_000)
        except Exception:  # noqa: BLE001 - busy pages never go idle; that's fine
            pass
        self.check()
        human.pause()
        return target

    def check(self) -> None:
        """Raise if the current page is a security check or a sign-in wall."""
        url = self.page.url
        if SIGNIN_URL.search(url):
            host = urlparse(url).hostname or "the site"
            raise SignInNeeded(
                f"{host} wants a sign-in. Run `uv run jobagent browser login`, sign in, then close the window.",
                url=url,
                screenshot_path=self.screenshot("signin"),
            )
        if CHALLENGE_URL.search(url) or self._looks_like_challenge():
            raise SecurityCheck(
                f"Security check on {urlparse(url).hostname}. Browsing there stopped for today. "
                "Open the site yourself in the agent browser (`uv run jobagent browser login`) to clear it.",
                url=url,
                screenshot_path=self.screenshot("security"),
            )

    def _looks_like_challenge(self) -> bool:
        """A challenge page is short and has a captcha or challenge wording.

        Normal pages often embed an invisible reCAPTCHA (for their login form) and job
        descriptions can say "unusual activity", so neither counts on a full page.
        """
        try:
            body = self.page.locator("body").inner_text(timeout=5_000)
        except Exception:  # noqa: BLE001 - page still loading; judge by URL only
            return False
        return is_challenge(body, self.page.locator(CHALLENGE_SELECTORS).count() > 0)

    def screenshot(self, label: str) -> str | None:
        try:
            SCREENSHOT_DIR.mkdir(parents=True, exist_ok=True)
            host = (urlparse(self.page.url).hostname or "page").replace(".", "_")
            path = SCREENSHOT_DIR / f"{datetime.now(UTC):%Y%m%d-%H%M%S}-{label}-{host}.png"
            self.page.screenshot(path=str(path))
            return str(path)
        except Exception:  # noqa: BLE001
            log.exception("Screenshot failed")
            return None

    def text(self, selector: str = "body", timeout: int = 5_000) -> str:
        try:
            return self.page.locator(selector).first.inner_text(timeout=timeout).strip()
        except Exception:  # noqa: BLE001
            return ""


def _launch(pw, headless: bool, channel: str, offscreen: bool = False):
    BROWSER_PROFILE_DIR.mkdir(exist_ok=True)
    args = ["--disable-blink-features=AutomationControlled", "--no-first-run"]
    if offscreen and not headless:
        args.append("--window-position=-3000,-3000")
    kwargs = dict(
        user_data_dir=str(BROWSER_PROFILE_DIR),
        headless=headless,
        viewport={"width": 1366, "height": 820},
        locale="en-IN",
        timezone_id="Asia/Kolkata",
        accept_downloads=False,  # agents never download files
        args=args,
    )
    if channel:
        try:
            return pw.chromium.launch_persistent_context(channel=channel, **kwargs)
        except Exception as e:  # noqa: BLE001
            log.warning("Chrome channel %r failed (%s); using Playwright's Chromium", channel, e)
    return pw.chromium.launch_persistent_context(**kwargs)


@contextmanager
def open_browser(
    ctx: AgentContext | None = None,
    budget: LinkedInBudget | None = None,
    headless: bool | None = None,
) -> Iterator[AgentBrowser]:
    """The agents' Chrome with its persistent profile. Closes when the block ends."""
    from playwright.sync_api import sync_playwright

    s = get_settings()
    with sync_playwright() as pw:
        headless = s.browser_headless if headless is None else headless
        context = _launch(pw, headless, s.browser_channel, s.browser_offscreen)
        context.set_default_timeout(20_000)
        try:
            yield AgentBrowser(context, ctx, budget)
        finally:
            try:
                context.close()
            except Exception:  # noqa: BLE001
                pass


def browser_profile_exists() -> bool:
    return Path(BROWSER_PROFILE_DIR / "Default").exists()


def chrome_executable() -> str | None:
    """Path to the installed Google Chrome, for the plain (non-automated) sign-in window."""
    import os
    import shutil

    candidates = [
        os.path.expandvars(r"%ProgramFiles%\Google\Chrome\Application\chrome.exe"),
        os.path.expandvars(r"%ProgramFiles(x86)%\Google\Chrome\Application\chrome.exe"),
        os.path.expandvars(r"%LocalAppData%\Google\Chrome\Application\chrome.exe"),
        "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    ]
    for c in candidates:
        if Path(c).exists():
            return c
    return shutil.which("chrome") or shutil.which("google-chrome")
