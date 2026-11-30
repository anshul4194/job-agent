# Scout agent

Finds new job postings and hands each one, links cleared by the Safety guard, to the Parser.

Status: built in phase 2. Code: `agent.py`, sources in `sources/`.

## Flow of a `scan` task

1. Load the profile (Supabase copy, else `private/profile.yaml`) and the URLs already seen in the last 30 days (`seen_postings` table).
2. Run each source in `profile.scout.sources` (or the task's `payload.sources`). Each source skips URLs it has already seen.
3. Remove duplicates, then check every link in one Safety guard batch. Blocked links are dropped from the posting and logged as `security` events. The posting itself is kept.
4. Record every posting's URL in `seen_postings`, queue one `parse` task per posting, then one `digest` task.

One source failing never stops the others:

| Problem | What happens |
| --- | --- |
| Security check or sign-in wall | `stuck` event with a screenshot, Telegram alert. On LinkedIn, both LinkedIn sources stop for this scan |
| LinkedIn budget used up | Source skipped, noted in the report and the digest |
| Anything else | `error` event with traceback; the other sources carry on |

## Sources

| Name | How | Notes |
| --- | --- | --- |
| `linkedin_posts` | Content search, past 24 h, sorted by date, for each query in `scout.linkedin_post_queries` | Posts found by their `urn:li:activity` id. "…more" is expanded. Only posts mentioning hiring and "product" are kept. Captures poster name and profile, time and links |
| `linkedin_jobs` | Job search for each target title × `scout.linkedin_job_locations`, last 24 h | Opens up to `linkedin_jobs_per_search` cards (clicks, not page views) and reads the details pane |
| `gmail` | Gmail API, read-only, `scout.gmail_query` | One alert email = one posting; the Parser splits it into jobs. LinkedIn tracking links become clean `/jobs/view/<id>/` links |
| `naukri` | `scout.naukri_search_urls`, or `naukri.com/<title>-jobs?jobAge=1` per target title | Needs headed Chrome: Akamai blocks headless |
| `iimjobs` | `scout.iimjobs_search_urls`, or `iimjobs.com/search?query=<title>` | |
| `protocoljobs` | `app.protocoljobs.ai/dashboard` with the Product filter clicked | Detail pages show card facts and a career-page link, not the full JD, without a sign-in |

The job boards share `boards.py`. Cards are found by **job link URL pattern**, not CSS classes. Each link grows to its card: the largest ancestor holding no other job link. Then up to `board_details_per_source` new jobs get their detail page opened for the full description. Titles without "product" are skipped before spending an LLM call.

## Rules

- Every page load goes through `AgentBrowser.goto` (`jobagent/browser/session.py`), which checks the URL with the Safety guard, charges the LinkedIn budget, waits like a person and checks for security pages.
- Human pace: 2 to 7 second pauses, small cursor moves, uneven scrolling with the odd scroll back up (`jobagent/browser/human.py`).
- LinkedIn budget (`jobagent/browser/budget.py`): `linkedin_max_sessions_per_day` (2) and `linkedin_max_page_views_per_day` (60) per IST day, stored in `logs/state/linkedin_budget.json`. With the defaults a scan uses about 6 LinkedIn page views (4 job searches and 2 post searches).
- Security checks are spotted by URL (`/checkpoint/`, `/authwall`, captcha) or by a short page with challenge wording or a captcha frame. Long pages never count, so a JD that mentions "unusual activity", or the invisible reCAPTCHA many sites embed, isn't mistaken for one.

## Settings (`scout:` in `private/profile.yaml`, all optional)

See `ScoutSettings` in `models.py` for every field and its default. Typical tweaks:

```yaml
scout:
  linkedin_job_locations: [India, Singapore]
  linkedin_post_queries: ["hiring product manager", "hiring senior product manager", "AI product manager hiring"]
  naukri_search_urls: ["https://www.naukri.com/product-manager-jobs-in-bengaluru?jobAge=1"]
```

## Trying and fixing a source

`uv run jobagent scout try <source>` runs one source in the agent browser and prints what it finds. Nothing is saved or queued. LinkedIn sources still use real page views. When a site changes its layout, a scan logs `No job cards found` or `Nothing found` with a screenshot in `output/screenshots/`. Fix the link pattern or selector in that source and re-run `scout try`.

**LinkedIn is not yet verified against a signed-in account.** The selectors follow LinkedIn's current markup, but the first real scan is the test. Run `scout try linkedin_jobs` once after `jobagent browser login` and check the output.
