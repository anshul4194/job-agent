"""Job boards: Naukri, iimjobs, Protocol Jobs.

Cards are found by job-link URL pattern rather than CSS class names (boards
rename classes often; their job URLs rarely change). Each job link is grown to
its card: the largest ancestor that holds no other job link. Then up to
`board_details_per_source` new jobs get their detail page opened for the full JD.

Checked live (Nov 2026):
    naukri     /job-listings-<slug>-<id>    needs headed Chrome (Akamai blocks headless)
    iimjobs    /j/<slug>-<id>               https://www.iimjobs.com/search?query=<title>
    protocol   /job/details?id=<id>         app.protocoljobs.ai/dashboard, "Product" domain filter
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from urllib.parse import parse_qs, quote, urlencode, urlparse

from jobagent.agents.scout.sources.base import ScanSession, Source
from jobagent.agents.scout.timeparse import parse_relative
from jobagent.browser import human
from jobagent.models import EventKind, JobSource, RawPosting

log = logging.getLogger(__name__)

TITLE_MUST_CONTAIN = ("product",)  # cheap pre-filter before spending an LLM call

CARDS_JS = """
(args) => {
  const re = new RegExp(args.pattern);
  const norm = h => args.stripQuery ? h.split('?')[0].split('#')[0] : h.split('#')[0];
  const jobLinks = n => new Set([...n.querySelectorAll('a[href]')].map(x => norm(x.href)).filter(h => re.test(h))).size;
  const out = [];
  const seen = new Set();
  for (const a of document.querySelectorAll('a[href]')) {
    const href = norm(a.href);
    if (!re.test(href) || seen.has(href)) continue;
    seen.add(href);
    let card = a;
    while (card.parentElement && card.parentElement !== document.body && jobLinks(card.parentElement) <= 1) {
      card = card.parentElement;
    }
    const pick = sel => { if (!sel) return null; const e = card.querySelector(sel); return e ? e.innerText.trim() : null; };
    out.push({
      href,
      title: (a.getAttribute('title') || a.innerText || '').trim().split('\\n')[0],
      company: pick(args.companySel),
      location: pick(args.locationSel),
      text: card.innerText.trim().slice(0, 2000),
    });
  }
  return out;
}
"""


@dataclass
class Card:
    href: str
    title: str
    text: str
    company: str | None = None
    location: str | None = None


class BoardSource(Source):
    source: JobSource
    link_pattern: str
    strip_query = True
    company_sel: str | None = None
    location_sel: str | None = None
    detail_marker: str | None = None  # text where the JD starts on a detail page
    # Some boards load results as JSON (Naukri's signed-in page has no job links at all).
    # When set, responses whose URL contains this are read as the page fetches them:
    # no extra requests, just what a person's browser receives anyway.
    api_pattern: str | None = None

    def search_urls(self, scan: ScanSession) -> list[str]:  # pragma: no cover - per board
        raise NotImplementedError

    def clean_url(self, href: str) -> str:
        return href

    def prepare(self, scan: ScanSession) -> None:
        """Hook run after each search page loads (e.g. click a filter)."""

    # ------------------------------------------------------------------ steps
    def cards_on_page(self, scan: ScanSession) -> list[Card]:
        page = scan.browser().page
        raw = page.evaluate(
            CARDS_JS,
            {
                "pattern": self.link_pattern,
                "stripQuery": self.strip_query,
                "companySel": self.company_sel,
                "locationSel": self.location_sel,
            },
        )
        return [Card(**{**c, "href": self.clean_url(c["href"])}) for c in raw]

    def cards_from_api(self, bodies: list) -> list[Card]:  # pragma: no cover - per board
        return []

    def _load_search(self, scan: ScanSession, url: str) -> tuple[list[Card], list]:
        """Open one search page; return link cards and any JSON result bodies it fetched."""
        b = scan.browser()
        bodies: list = []

        def grab(resp) -> None:
            if self.api_pattern and self.api_pattern in resp.url:
                try:
                    bodies.append(resp.json())
                except Exception:  # noqa: BLE001 - not JSON, or body gone
                    pass

        b.page.on("response", grab)
        try:
            b.goto(url, found_in=f"{self.name} search")
            self.prepare(scan)
            human.wiggle(b.page)
            human.scroll(b.page, times=3)
            return self.cards_on_page(scan), bodies
        finally:
            b.page.remove_listener("response", grab)

    def detail_text(self, scan: ScanSession, url: str) -> tuple[str, list[str]]:
        b = scan.browser()
        b.goto(url, found_in=f"{self.name} job page")
        human.scroll(b.page, times=1)
        body = b.text()
        if self.detail_marker and self.detail_marker in body:
            body = body[body.index(self.detail_marker) :]
        host = urlparse(url).hostname or ""
        links = b.page.eval_on_selector_all("a[href]", "els => els.map(e => e.href)")
        external = [h for h in links if h.startswith("http") and (urlparse(h).hostname or "") != host]
        human.read_pause(body)
        return body[:8000], list(dict.fromkeys(external))[:10]

    def collect(self, scan: ScanSession) -> list[RawPosting]:
        sc = scan.profile.scout
        cards: dict[str, Card] = {}
        for url in self.search_urls(scan):
            b = scan.browser()
            link_cards, bodies = self._load_search(scan, url)
            found = self.cards_from_api(bodies) + link_cards  # API cards carry more detail
            if not found:
                shot = b.screenshot(f"{self.name}-no-cards")
                scan.ctx.log(
                    self.name,
                    f"No job cards found on {url}. The page layout may have changed.",
                    kind=EventKind.ERROR,
                    url=url,
                    screenshot_path=shot,
                )
            for c in found:
                cards.setdefault(c.href, c)

        max_age = timedelta(days=scan.profile.preferences.max_job_age_days)
        now = datetime.now(UTC)
        fresh: list[Card] = []
        for c in cards.values():
            if not scan.is_new(c.href):
                continue
            if not any(w in c.title.lower() for w in TITLE_MUST_CONTAIN):
                continue
            posted = parse_relative(c.text, now)
            if posted and now - posted > max_age:
                continue
            fresh.append(c)

        postings: list[RawPosting] = []
        for i, c in enumerate(fresh):
            text, urls = c.text, [c.href]
            if i < sc.board_details_per_source:
                try:
                    detail, external = self.detail_text(scan, c.href)
                    text = f"{c.text}\n\n--- Job page ---\n{detail}"
                    urls += external
                except Exception as e:  # noqa: BLE001 - keep the card even if its page fails
                    if type(e).__name__ in ("SecurityCheck", "SignInNeeded", "BudgetExhausted"):
                        raise
                    log.info("Detail page failed for %s: %s", c.href, e)
            postings.append(
                RawPosting(
                    source=self.source,
                    source_url=c.href,
                    text=text,
                    urls=urls,
                    posted_at=parse_relative(c.text),
                    company=c.company,
                    title=c.title if c.company else None,  # hints only count as a pair
                    location=c.location,
                )
            )
        return postings


# --------------------------------------------------------------------------- the boards
def _slug(title: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")


class NaukriSource(BoardSource):
    name = "naukri"
    source = JobSource.NAUKRI
    link_pattern = r"naukri\.com/job-listings-"
    company_sel = "a.comp-name, .comp-name"
    location_sel = ".locWdth, .loc-wrap, .location"
    detail_marker = "Job description"

    api_pattern = "/jobapi/v3/search"

    def cards_from_api(self, bodies: list) -> list[Card]:
        cards = []
        for body in bodies:
            for j in (body or {}).get("jobDetails", []) if isinstance(body, dict) else []:
                path = j.get("jdURL") or ""
                if not path or not j.get("title"):
                    continue
                href = path if path.startswith("http") else f"https://www.naukri.com{path}"
                labels = {
                    p.get("type"): p.get("label") for p in j.get("placeholders", []) if isinstance(p, dict)
                }
                desc = re.sub(r"<[^>]+>", " ", j.get("jobDescription") or "")
                text = "\n".join(
                    x
                    for x in (
                        j["title"],
                        j.get("companyName"),
                        " | ".join(v for v in labels.values() if v) or j.get("experienceText"),
                        f"Skills: {j['tagsAndSkills']}" if j.get("tagsAndSkills") else None,
                        desc.strip(),
                        f"Posted {j['footerPlaceholderLabel']}" if j.get("footerPlaceholderLabel") else None,
                    )
                    if x
                )
                cards.append(
                    Card(
                        href=href.split("?")[0],
                        title=j["title"],
                        text=text[:2000],
                        company=j.get("companyName"),
                        location=labels.get("location"),
                    )
                )
        return cards

    def search_urls(self, scan: ScanSession) -> list[str]:
        sc = scan.profile.scout
        if sc.naukri_search_urls:
            return sc.naukri_search_urls
        return [
            f"https://www.naukri.com/{_slug(t)}-jobs?jobAge=1" for t in scan.profile.preferences.target_titles
        ]


class IimjobsSource(BoardSource):
    name = "iimjobs"
    source = JobSource.IIMJOBS
    link_pattern = r"iimjobs\.com/j/"

    def search_urls(self, scan: ScanSession) -> list[str]:
        sc = scan.profile.scout
        if sc.iimjobs_search_urls:
            return sc.iimjobs_search_urls
        return [
            f"https://www.iimjobs.com/search?query={quote(t.lower())}"
            for t in scan.profile.preferences.target_titles
        ]


class ProtocolJobsSource(BoardSource):
    name = "protocoljobs"
    source = JobSource.PROTOCOL
    link_pattern = r"protocoljobs\.ai/job/details\?id="
    strip_query = False
    company_sel = ".fd-co"

    def search_urls(self, scan: ScanSession) -> list[str]:
        url = scan.profile.scout.protocoljobs_url
        if urlparse(url).hostname in ("protocoljobs.ai", "www.protocoljobs.ai"):
            url = "https://app.protocoljobs.ai/dashboard"  # the homepage is marketing; jobs live here
        return [url]

    def prepare(self, scan: ScanSession) -> None:
        page = scan.browser().page
        try:
            page.get_by_text("Product", exact=True).first.click(timeout=8_000)
            human.pause(2, 4)
        except Exception:  # noqa: BLE001 - no filter: take all roles, the title pre-filter still applies
            log.info("Protocol Jobs: Product filter not found")

    def clean_url(self, href: str) -> str:
        p = urlparse(href)
        job_id = parse_qs(p.query).get("id", [""])[0]
        return f"{p.scheme}://{p.netloc}{p.path}?{urlencode({'id': job_id})}"
