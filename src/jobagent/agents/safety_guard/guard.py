"""Link checks used by every agent before it opens a URL.

    verdicts = check_urls(urls, ctx, found_in="linkedin post by X")
    safe = [v.url for v in verdicts.values() if v.ok]      # v.url is the expanded URL

Order of checks for each URL:
    1. shape: http(s) only, HTTPS required, no IP-address hosts, no punycode hosts
    2. URL shorteners (bit.ly, lnkd.in, ...) are expanded by following redirects
       without rendering anything; every hop must pass the shape rules
    3. look-alike domains (linkedln.com, naukri-jobs.com.evil.xyz) are blocked
    4. file downloads other than PDF or DOCX are blocked
    5. Google Safe Browsing, one batched lookup for everything that passed

Each block writes a `security` event. Results are cached for CACHE_SECONDS.
Network calls (`_expand_once`, `_safe_browsing`) are small functions tests monkeypatch.
"""

from __future__ import annotations

import ipaddress
import logging
import re
import time
from dataclasses import dataclass
from typing import TYPE_CHECKING
from urllib.parse import urljoin, urlparse

import httpx

from jobagent import __version__
from jobagent.config import get_settings
from jobagent.models import EventKind

if TYPE_CHECKING:
    from jobagent.agents.base import AgentContext

log = logging.getLogger(__name__)

AGENT = "safety_guard"
CACHE_SECONDS = 6 * 3600
MAX_HOPS = 6

KNOWN_GOOD = {
    "linkedin.com",
    "naukri.com",
    "iimjobs.com",
    "hirist.tech",
    "protocoljobs.ai",
    "greenhouse.io",
    "lever.co",
    "myworkdayjobs.com",
    "workday.com",
    "ashbyhq.com",
    "smartrecruiters.com",
    "google.com",
    "gmail.com",
    "instahyre.com",
    "wellfound.com",
    "cutshort.io",
    "keka.com",
    "darwinbox.in",
    "zohorecruit.com",
    "zohorecruit.in",
    "freshteam.com",
    "workable.com",
    "recruitee.com",
    "bamboohr.com",
    "icims.com",
    "successfactors.com",
    "taleo.net",
    "oraclecloud.com",
    "eightfold.ai",
}
# Brands a phisher would imitate to reach a job seeker: brand label -> real domain.
# Look-alike checks only compare against these, so ordinary company domains never trip them.
BRANDS = {
    "linkedin": "linkedin.com",
    "naukri": "naukri.com",
    "iimjobs": "iimjobs.com",
    "greenhouse": "greenhouse.io",
    "myworkdayjobs": "myworkdayjobs.com",
    "smartrecruiters": "smartrecruiters.com",
    "ashbyhq": "ashbyhq.com",
    "protocoljobs": "protocoljobs.ai",
    "instahyre": "instahyre.com",
    "wellfound": "wellfound.com",
    "google": "google.com",
    "gmail": "gmail.com",
}
# Real domains that contain a brand name.
BRAND_EXTRA_DOMAINS = {"googleusercontent.com", "googleapis.com", "googlegroups.com", "licdn.com"}
SHORTENERS = {
    "bit.ly",
    "lnkd.in",
    "t.co",
    "tinyurl.com",
    "goo.gl",
    "forms.gle",
    "ow.ly",
    "buff.ly",
    "rb.gy",
    "shorturl.at",
    "cutt.ly",
    "is.gd",
    "rebrand.ly",
    "t.ly",
    "tiny.cc",
    "bl.ink",
    "s.id",
}
# Path endings that mean "this is a file". PDF and DOCX are allowed; the rest are blocked.
FILE_EXTENSIONS = {
    ".exe", ".msi", ".bat", ".cmd", ".scr", ".ps1", ".vbs", ".js", ".jar", ".apk", ".dmg", ".pkg",
    ".iso", ".img", ".zip", ".rar", ".7z", ".gz", ".tar", ".doc", ".docm", ".xls", ".xlsm", ".xlsx",
    ".ppt", ".pptm", ".pptx", ".rtf", ".hta", ".lnk", ".svg", ".html.zip",
}  # fmt: skip
ALLOWED_FILES = {".pdf", ".docx"}
# Second-level labels under country codes: careers.example.co.in -> example.co.in
_SECOND_LEVEL = {"co", "com", "net", "org", "ac", "gov", "edu", "ltd", "plc"}


@dataclass(frozen=True)
class Verdict:
    ok: bool
    url: str  # the URL to use: expanded when the original was a shortener
    original: str
    reason: str = ""
    known_good: bool = False


_cache: dict[str, tuple[float, Verdict]] = {}


# --------------------------------------------------------------------------- domain helpers
def registrable_domain(host: str) -> str:
    """Approximate eTLD+1: jobs.lever.co -> lever.co, careers.tata.co.in -> tata.co.in."""
    parts = host.lower().strip(".").split(".")
    if len(parts) >= 3 and len(parts[-1]) == 2 and parts[-2] in _SECOND_LEVEL:
        return ".".join(parts[-3:])
    return ".".join(parts[-2:])


def _label(domain: str) -> str:
    return domain.split(".")[0]


def _edit_distance(a: str, b: str) -> int:
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return prev[-1]


def _deconfuse(label: str) -> str:
    """Map common look-alike characters so linkedln / 1inkedin / rnicrosoft compare equal."""
    return label.replace("rn", "m").replace("vv", "w").translate(str.maketrans("0135l", "oiesi"))


def lookalike_of(host: str) -> str | None:
    """Return the known-good domain this host imitates, or None."""
    host = host.lower()
    domain = registrable_domain(host)
    if domain in KNOWN_GOOD or domain in BRAND_EXTRA_DOMAINS:
        return None
    # brand placed in a subdomain of something else: linkedin.com.jobs-apply.xyz
    for good in BRANDS.values():
        if host.startswith(good + ".") or f".{good}." in host:
            return good
    label = _label(domain)
    for brand, good in BRANDS.items():
        if label == brand:
            # linkedin.jobs, naukri.co: the brand on a domain it doesn't own (Google owns many)
            if brand != "google":
                return good
            continue
        if _deconfuse(label) == _deconfuse(brand) or _edit_distance(label, brand) <= (
            1 if len(brand) < 7 else 2
        ):
            return good
        # brand plus filler: linkedin-careers.com, naukrijobs.in
        if brand in label:
            return good
    return None


def _is_ip(host: str) -> bool:
    try:
        ipaddress.ip_address(host.strip("[]"))
        return True
    except ValueError:
        return bool(re.fullmatch(r"\d+", host))  # decimal-encoded IPs like http://3232235777


def shape_problem(url: str) -> str | None:
    """Rules that need no network. Returns a reason to block, or None."""
    p = urlparse(url)
    if p.scheme not in ("http", "https"):
        return f"not a web link ({p.scheme or 'no scheme'})"
    if p.scheme != "https":
        return "not HTTPS"
    host = (p.hostname or "").lower()
    if p.username or p.password or "@" in p.netloc:
        return "user name in link (common phishing trick)"
    if host and _is_ip(host):
        return "IP address instead of a domain"
    if not host or "." not in host:
        return "no proper host name"
    if "xn--" in host:
        return "punycode domain (possible look-alike)"
    good = lookalike_of(host)
    if good:
        return f"looks like {good} but isn't"
    path = p.path.lower()
    for ext in sorted(FILE_EXTENSIONS, key=len, reverse=True):
        if path.endswith(ext):
            return f"file download ({ext}); only PDF and DOCX are allowed"
    return None


def is_known_good(url: str) -> bool:
    host = (urlparse(url).hostname or "").lower()
    return registrable_domain(host) in KNOWN_GOOD


# --------------------------------------------------------------------------- network steps
def _expand_once(url: str) -> str | None:
    """One redirect hop without rendering. Returns the next URL, or None at the end."""
    with httpx.Client(timeout=10, follow_redirects=False, headers={"User-Agent": "Mozilla/5.0"}) as c:
        r = c.head(url)
        if r.status_code in (405, 403, 400):  # some shorteners refuse HEAD
            r = c.get(url)
        if r.is_redirect and r.headers.get("location"):
            return urljoin(url, r.headers["location"])
        if urlparse(url).hostname == "lnkd.in" and r.status_code == 200:
            # LinkedIn shows an interstitial page instead of redirecting
            page = r.text if r.request.method == "GET" else c.get(url).text
            m = re.search(r'data-tracking-control-name="external_url_click"[^>]*href="([^"]+)"', page)
            if not m:
                m = re.search(r'href="([^"]+)"[^>]*data-tracking-control-name="external_url_click"', page)
            return m.group(1).replace("&amp;", "&") if m else None
    return None


def expand(url: str) -> tuple[str, str | None]:
    """Follow shortener redirects. Returns (final_url, problem or None)."""
    current = url
    for _ in range(MAX_HOPS):
        host = (urlparse(current).hostname or "").lower()
        if host not in SHORTENERS:
            return current, None
        try:
            nxt = _expand_once(current)
        except httpx.HTTPError as e:
            return current, f"short link could not be expanded ({type(e).__name__})"
        if not nxt:
            return current, "short link could not be expanded"
        problem = shape_problem(nxt)
        if problem:
            return nxt, f"short link leads to a bad link: {problem}"
        current = nxt
    return current, "too many redirects"


class SafeBrowsingKeyRejected(RuntimeError):
    """The key isn't valid for Safe Browsing (e.g. a Gemini-only key). A setup problem, not an outage."""


_key_rejected: str | None = None  # set once per process so the warning isn't repeated


def safe_browsing_status() -> str:
    """ "ready", "no key" or "key rejected: <reason>". Used by `doctor` and `link check`."""
    if not get_settings().safe_browsing_key:
        return "no key"
    try:
        _safe_browsing_call(["https://example.com/"])
        return "ready"
    except SafeBrowsingKeyRejected as e:
        return f"key rejected: {e}"
    except httpx.HTTPError as e:
        return f"unreachable ({type(e).__name__})"


def _safe_browsing(urls: list[str]) -> set[str] | None:
    """URLs Google Safe Browsing flags.

    Returns set() when there's nothing to check or no usable key (rules only), and
    None when the service is temporarily unavailable (check_urls then fails closed).
    """
    global _key_rejected
    if not urls or not get_settings().safe_browsing_key or _key_rejected:
        return set()
    try:
        return _safe_browsing_call(urls)
    except SafeBrowsingKeyRejected as e:
        _key_rejected = str(e)
        log.warning(
            "Safe Browsing key rejected (%s): checking links by rules only. See docs/SETUP.md step 7.", e
        )
        return set()
    except httpx.HTTPError as e:
        log.warning(
            "Safe Browsing lookup failed: %s", type(e).__name__
        )  # never log the URL: it may hold a key
        return None


def _safe_browsing_call(urls: list[str]) -> set[str]:
    key = get_settings().safe_browsing_key or ""
    body = {
        "client": {"clientId": "jobagent", "clientVersion": __version__},
        "threatInfo": {
            "threatTypes": [
                "MALWARE",
                "SOCIAL_ENGINEERING",
                "UNWANTED_SOFTWARE",
                "POTENTIALLY_HARMFUL_APPLICATION",
            ],
            "platformTypes": ["ANY_PLATFORM"],
            "threatEntryTypes": ["URL"],
            "threatEntries": [{"url": u} for u in urls],
        },
    }
    # The key goes in a header, never the URL, so it can't leak into logs or tracebacks.
    r = httpx.post(
        "https://safebrowsing.googleapis.com/v4/threatMatches:find",
        headers={"x-goog-api-key": key},
        json=body,
        timeout=15,
    )
    if r.status_code in (400, 401, 403):
        try:
            msg = r.json()["error"]["message"]
        except (ValueError, KeyError, TypeError):
            msg = f"HTTP {r.status_code}"
        raise SafeBrowsingKeyRejected(msg[:200])
    if r.status_code != 200:
        raise httpx.HTTPStatusError(f"HTTP {r.status_code}", request=r.request, response=r)
    return {m["threat"]["url"] for m in r.json().get("matches", [])}


# --------------------------------------------------------------------------- public API
def _block(ctx: AgentContext | None, original: str, url: str, reason: str, found_in: str) -> Verdict:
    if ctx is not None:
        ctx.log(
            AGENT,
            f"Blocked link: {reason}",
            kind=EventKind.SECURITY,
            url=original,
            details={"reason": reason, "found_in": found_in, "expanded": url if url != original else None},
        )
    return Verdict(ok=False, url=url, original=original, reason=reason)


def check_urls(urls: list[str], ctx: AgentContext | None = None, found_in: str = "") -> dict[str, Verdict]:
    """Check many links at once. Keys are the original URLs."""
    out: dict[str, Verdict] = {}
    pending: dict[str, str] = {}  # original -> expanded, waiting for Safe Browsing
    now = time.time()
    for original in dict.fromkeys(u.strip() for u in urls if u and u.strip()):
        hit = _cache.get(original)
        if hit and now - hit[0] < CACHE_SECONDS:
            out[original] = hit[1]
            continue
        if urlparse(original).scheme in ("mailto", "tel"):
            out[original] = Verdict(ok=False, url=original, original=original, reason="not a web link")
            continue  # contact details, not links: nothing to open, nothing to log
        problem = shape_problem(original)
        if problem:
            out[original] = _block(ctx, original, original, problem, found_in)
            continue
        final, problem = expand(original)
        if problem:
            out[original] = _block(ctx, original, final, problem, found_in)
            continue
        pending[original] = final

    if pending:
        flagged = _safe_browsing(sorted(set(pending.values())))
        for original, final in pending.items():
            good = is_known_good(final)
            if flagged is None and not good:
                # Safe Browsing unavailable: only known job sites get through, others wait for a later scan.
                if get_settings().safe_browsing_key:
                    out[original] = _block(
                        ctx, original, final, "Safe Browsing unavailable; will retry", found_in
                    )
                    continue
            if flagged and final in flagged:
                out[original] = _block(ctx, original, final, "flagged by Google Safe Browsing", found_in)
                continue
            out[original] = Verdict(ok=True, url=final, original=original, known_good=good)

    for original, v in out.items():
        if v.reason != "Safe Browsing unavailable; will retry":
            _cache[original] = (now, v)
    return out


def check_url(url: str, ctx: AgentContext | None = None, found_in: str = "") -> Verdict:
    return check_urls([url], ctx, found_in)[url.strip()]


def safe_urls(urls: list[str], ctx: AgentContext | None = None, found_in: str = "") -> list[str]:
    """Only the links that passed, expanded, in their original order."""
    return [v.url for v in check_urls(urls, ctx, found_in).values() if v.ok]
