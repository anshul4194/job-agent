# Safety guard agent

Checks every link before any agent opens it. Suspicious links are skipped and logged.

Status: built in phase 2. Code: `guard.py` (the checks) and `agent.py` (registry entry). It's a library the Scout, Parser, browser and (phase 4) Applicator call, not a queue consumer, so `handles` is empty.

## Use

```python
from jobagent.agents.safety_guard.guard import check_urls, check_url, safe_urls

verdicts = check_urls(urls, ctx, found_in="linkedin post 123")  # {original: Verdict(ok, url, reason)}
```

`Verdict.url` is the link to use, already expanded if the original was a short link. `AgentBrowser.goto` calls `check_url` itself, so nothing opens a page without a check.

## Checks, in order

1. **Shape** (no network): http(s) only, HTTPS required, no user name in the link, no IP-address hosts (including decimal ones), no punycode hosts.
2. **Look-alikes**: compared only against brands a phisher would copy (`BRANDS`: LinkedIn, Naukri, iimjobs, Greenhouse, Workday, Google, Gmail and others). Catches `linkedln.com`, `1inkedin.com`, `linkedin.com.jobs-apply.xyz`, `linkedin-careers.com` and `linkedin.jobs`. Ordinary company domains are never compared, so `cleverbridge.com` passes.
3. **Files**: links ending in executable, archive, macro or Office extensions are blocked. PDF and DOCX are allowed.
4. **Short links** (`bit.ly`, `lnkd.in`, `forms.gle` and others) are followed hop by hop with HEAD or GET, never rendered. Every hop must pass step 1, and LinkedIn's `lnkd.in` interstitial page is read for its target.
5. **Google Safe Browsing**: one batched lookup for everything that passed. Uses `SAFE_BROWSING_API_KEY` (docs/SETUP.md step 7), else `GEMINI_API_KEY`. New-style Gemini keys (`AQ.`...) are rejected by Safe Browsing. The key goes in a header, never the URL, so it can't leak into logs.
   - No key, or the key is rejected (400/401/403): rules only, with one warning per run. `jobagent doctor` and `link check` show which.
   - Service temporarily down (5xx, network): only known job sites (`KNOWN_GOOD`) get through. Other links are blocked as "will retry" and not cached, so the next scan tries again.

Each block writes a `security` event with the URL, the reason and where it was found. Verdicts are cached for 6 hours.

`uv run jobagent link check <url>` shows the verdict for one link and whether Safe Browsing is reachable.
