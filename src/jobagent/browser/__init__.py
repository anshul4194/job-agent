"""The agents' own Chrome: a dedicated, persistent profile driven by Playwright.

    from jobagent.browser import open_browser, human
    with open_browser() as b:
        b.goto("https://www.naukri.com/...")
        human.scroll(b.page, times=3)

Sign-ins (LinkedIn, Naukri) live in `browser-profile/` (git-ignored) and survive
between runs. Sign in once with `uv run jobagent browser login`.
"""

from jobagent.browser.budget import BudgetExhausted, LinkedInBudget
from jobagent.browser.session import AgentBrowser, SecurityCheck, open_browser

__all__ = ["AgentBrowser", "BudgetExhausted", "LinkedInBudget", "SecurityCheck", "open_browser"]
