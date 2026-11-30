# Digest agent

Sends the day's ranked list to Telegram once a scan's jobs are parsed and scored.

Status: built in phase 2. Code: `agent.py`.

## How it works

1. The Scout queues one `digest` task at the end of every scan, behind its `parse` tasks.
2. When the digest runs, it checks for queued `parse` or `score` tasks. If there are any, it queues a fresh copy of itself behind them and finishes (up to 30 times; a fresh task doesn't use up retries).
3. When nothing is left, it takes the jobs created since the scan started, keeps those still `New`, and sends the top 10 by score: score, title, company, city, the one-line reason and the apply link.
4. It also lists any source that didn't finish cleanly (security check, sign-in needed, budget used, error), and says so when fewer than `daily_min_new_jobs` new jobs turned up.

Set `DASHBOARD_URL` in `.env` to add a link to the dashboard at the end of the message.
