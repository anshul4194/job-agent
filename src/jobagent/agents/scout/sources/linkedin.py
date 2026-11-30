"""LinkedIn: job search and hiring posts, in your signed-in agent browser.

Budget (hard rule 7): every page load goes through `AgentBrowser.goto`, which
charges `LinkedInBudget` (2 sessions, ~60 views a day by default). Clicking a
card or "see more" is not a page view. A scan uses one session for both sources:
one view per job search plus one per post query (about 6 views with defaults).

Elements are found by stable things where possible: job links (/jobs/view/<id>),
post ids (urn:li:activity:<id>), then class names as hints. When a page yields
nothing, an `error` event with a screenshot says so: LinkedIn changed its layout.
These selectors were written against LinkedIn's Nov 2026 markup but not yet run on
your account; the first real scan is the test (see the Scout README).
"""

from __future__ import annotations

import logging
import re
from urllib.parse import quote, urlencode

from jobagent.agents.scout.sources.base import ScanSession, Source
from jobagent.agents.scout.timeparse import parse_relative
from jobagent.browser import human
from jobagent.models import EventKind, JobSource, RawPosting

log = logging.getLogger(__name__)

JOB_ID = re.compile(r"/jobs/view/(?:[^/?]*-)?(\d{6,})")
HIRING = re.compile(
    r"\b(hiring|we'?re looking|i'?m looking for|looking for an?|open (role|position)|opening|join (our|my) team|"
    r"vacanc|apply|send (your|me your) (cv|resume)|dm me|referr?al)\b",
    re.I,
)

DETAIL_SELECTORS = (
    ".jobs-search__job-details--wrapper",
    ".jobs-search__job-details",
    ".jobs-details",
    ".job-view-layout",
    "#job-details",
    ".jobs-description",
    ".scaffold-layout__detail",
)

JOB_CARDS_JS = """
() => {
  const out = []; const seen = new Set();
  for (const a of document.querySelectorAll('a[href*="/jobs/view/"]')) {
    const m = a.href.match(/\\/jobs\\/view\\/(?:[^/?]*-)?(\\d{6,})/);
    if (!m || seen.has(m[1])) continue;
    seen.add(m[1]);
    const card = a.closest('li, .job-card-container, .base-card') || a.parentElement;
    const pick = sel => { const e = card.querySelector(sel); return e ? e.innerText.trim().split('\\n')[0] : null; };
    out.push({
      id: m[1],
      title: (a.getAttribute('aria-label') || a.innerText || '').trim().split('\\n')[0],
      company: pick('.artdeco-entity-lockup__subtitle, .job-card-container__primary-description, .base-search-card__subtitle'),
      location: pick('.artdeco-entity-lockup__caption, .job-card-container__metadata-item, .job-search-card__location'),
      text: card.innerText.trim().slice(0, 1500),
    });
  }
  return out;
}
"""

POSTS_JS = """
() => {
  const out = []; const seen = new Set();
  const nodes = document.querySelectorAll('[data-urn*="urn:li:activity:"], [data-id*="urn:li:activity:"], [data-view-tracking-scope*="activity"]');
  for (const n of nodes) {
    const raw = n.getAttribute('data-urn') || n.getAttribute('data-id') || n.getAttribute('data-view-tracking-scope') || '';
    const m = raw.match(/urn:li:activity:(\\d+)/);
    if (!m || seen.has(m[1])) continue;
    seen.add(m[1]);
    const actor = n.querySelector('a[href*="/in/"], a[href*="/company/"]');
    const nameEl = n.querySelector('.update-components-actor__title span[aria-hidden="true"], .update-components-actor__name, .update-components-actor__title');
    const textEl = n.querySelector('.update-components-text, .feed-shared-update-v2__description, .feed-shared-inline-show-more-text');
    let when = null;
    for (const s of n.querySelectorAll('.update-components-actor__sub-description, span')) {
      const t = (s.innerText || '').trim();
      if (/^\\d+\\s*(m|h|d|w|mo|min|hr)\\b/i.test(t) && t.length < 40) { when = t; break; }
    }
    const links = [...n.querySelectorAll('a[href]')].map(a => a.href)
      .filter(h => !/linkedin\\.com\\/(in|company|feed|search|hashtag|school|groups)\\//.test(h));
    out.push({
      id: m[1],
      poster: nameEl ? nameEl.innerText.trim().split('\\n')[0] : null,
      poster_url: actor ? actor.href.split('?')[0] : null,
      text: (textEl ? textEl.innerText : n.innerText).trim().slice(0, 6000),
      when,
      links: [...new Set(links)].slice(0, 20),
    });
  }
  return out;
}
"""


def _no_results(scan: ScanSession, source: str, url: str) -> None:
    shot = scan.browser().screenshot(f"{source}-empty")
    scan.ctx.log(
        source,
        f"Nothing found on {url}. Either no results today or LinkedIn's layout changed (see screenshot).",
        kind=EventKind.ERROR,
        url=url,
        screenshot_path=shot,
    )


class LinkedInJobsSource(Source):
    name = "linkedin_jobs"
    linkedin = True

    @staticmethod
    def search_url(title: str, location: str) -> str:
        q = {"keywords": title, "location": location, "f_TPR": "r86400", "sortBy": "DD"}
        return "https://www.linkedin.com/jobs/search/?" + urlencode(q, quote_via=quote)

    def _detail(self, scan: ScanSession) -> str:
        b = scan.browser()
        for sel in DETAIL_SELECTORS:
            t = b.text(sel, timeout=3_000)
            if len(t) > 200:
                return t
        return ""

    def collect(self, scan: ScanSession) -> list[RawPosting]:
        sc = scan.profile.scout
        postings: list[RawPosting] = []
        seen: set[str] = set()
        for title in scan.profile.preferences.target_titles:
            for location in sc.linkedin_job_locations:
                url = self.search_url(title, location)
                b = scan.browser()
                b.goto(url, found_in="linkedin job search")
                human.wiggle(b.page)
                human.scroll(b.page, times=2)
                cards = b.page.evaluate(JOB_CARDS_JS)
                if not cards:
                    _no_results(scan, self.name, url)
                    continue
                opened = 0
                for c in cards:
                    job_url = f"https://www.linkedin.com/jobs/view/{c['id']}/"
                    if job_url in seen or not scan.is_new(job_url):
                        continue
                    seen.add(job_url)
                    if opened >= sc.linkedin_jobs_per_search:
                        break
                    text = c["text"]
                    try:
                        before = b.page.url
                        b.page.locator(f'a[href*="/jobs/view/"][href*="{c["id"]}"]').first.click(
                            timeout=8_000
                        )
                        human.pause(2, 5)
                        # Normally the card opens in the side pane. If it loaded a whole page
                        # instead, that page (and the way back) count against the budget.
                        navigated = "/jobs/view/" in b.page.url and "/jobs/view/" not in before
                        if navigated:
                            scan.budget().view()
                        b.check()
                        detail = self._detail(scan) or (b.text("main") if navigated else "")
                        if detail:
                            text = f"{c['text']}\n\n--- Job details ---\n{detail}"
                            human.read_pause(detail)
                        if navigated:
                            scan.budget().view()
                            b.page.go_back(wait_until="domcontentloaded")
                            human.pause()
                            b.check()
                    except Exception as e:  # noqa: BLE001 - keep the card text
                        if type(e).__name__ in ("SecurityCheck", "SignInNeeded", "BudgetExhausted"):
                            raise
                        log.info("LinkedIn card click failed: %s", e)
                    opened += 1
                    postings.append(
                        RawPosting(
                            source=JobSource.LINKEDIN_JOB,
                            source_url=job_url,
                            text=text[:12_000],
                            urls=[job_url],
                            posted_at=parse_relative(c["text"]),
                            company=c.get("company"),
                            title=c.get("title") if c.get("company") else None,
                            location=c.get("location"),
                        )
                    )
        return postings


class LinkedInPostsSource(Source):
    name = "linkedin_posts"
    linkedin = True

    @staticmethod
    def search_url(query: str) -> str:
        q = {"keywords": query, "datePosted": '"past-24h"', "sortBy": '"date_posted"'}
        return "https://www.linkedin.com/search/results/content/?" + urlencode(q, quote_via=quote)

    def _expand_all(self, scan: ScanSession) -> None:
        """Click the "…more" buttons so full post text is in the page."""
        page = scan.browser().page
        buttons = page.locator(
            "button.feed-shared-inline-show-more-text__see-more-less-toggle, button[aria-label*='see more' i]"
        )
        for i in range(min(buttons.count(), 25)):
            try:
                buttons.nth(i).click(timeout=2_000)
                human.short_pause()
            except Exception:  # noqa: BLE001
                continue

    def collect(self, scan: ScanSession) -> list[RawPosting]:
        sc = scan.profile.scout
        postings: list[RawPosting] = []
        seen: set[str] = set()
        for query in sc.linkedin_post_queries:
            url = self.search_url(query)
            b = scan.browser()
            b.goto(url, found_in="linkedin post search")
            human.wiggle(b.page)
            human.scroll(b.page, times=sc.linkedin_post_scrolls)
            b.check()
            self._expand_all(scan)
            posts = b.page.evaluate(POSTS_JS)
            if not posts:
                _no_results(scan, self.name, url)
                continue
            for p in posts:
                post_url = f"https://www.linkedin.com/feed/update/urn:li:activity:{p['id']}/"
                if post_url in seen or not scan.is_new(post_url):
                    continue
                seen.add(post_url)
                text = p["text"] or ""
                if not (HIRING.search(text) and "product" in text.lower()):
                    continue  # not a PM hiring post; don't spend an LLM call on it
                postings.append(
                    RawPosting(
                        source=JobSource.LINKEDIN_POST,
                        source_url=post_url,
                        text=text,
                        urls=p["links"],
                        posted_at=parse_relative(p["when"]),
                        poster_name=p["poster"],
                        poster_profile_url=p["poster_url"],
                    )
                )
        return postings
