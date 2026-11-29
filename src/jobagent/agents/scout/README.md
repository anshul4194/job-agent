# Scout agent

Finds new job postings and hands each raw posting to the Safety guard.

Status: planned for phase 2. Code: `agent.py`.

## Sources (one plug-in module each, under `sources/`)

| Source | How | Notes |
| --- | --- | --- |
| LinkedIn feed posts | Playwright, your signed-in Chrome profile | Hiring posts from your feed. Captures poster name and profile, post date, any email or apply link, and whether it says "DM me" |
| LinkedIn jobs | Playwright | Job search for each target title and location, last 24 hours |
| Gmail | Gmail API, read-only | Job alert emails (LinkedIn, Naukri, iimjobs, others) |
| Naukri | Playwright | Saved search URLs |
| iimjobs | Playwright | Saved search URLs |
| Protocol Jobs | Playwright | https://protocoljobs.ai/ listings |

## Rules

- Human pace: random 2 to 7 second pauses, small random cursor moves and scrolls, read the page before acting.
- LinkedIn budget: at most 2 sessions a day and about 60 page views in total. Stop at once on any security check page, log a `stuck` event, and alert on Telegram.
- Never open a link or file the Safety guard hasn't cleared.
- Output: one `parse` task per raw posting, with the raw text and URLs in the payload.
