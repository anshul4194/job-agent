# Parser agent

Turns a raw posting into a structured `Job` and merges duplicates.

Status: planned for phase 2. Code: `agent.py`.

## Steps

1. Gemini Flash extracts: company, title, location, remote, salary text, posted date, apply method (link, email, DM), apply URL, contact email, poster, a 3-line summary and the key requirements.
2. Builds `dedupe_key` = normalized company + normalized title + city. A second sighting of the same job updates the existing row (keeping the best apply link) instead of adding a row.
3. Drops jobs that break hard filters in your preferences (excluded companies or keywords, older than `max_job_age_days`).
4. Queues a `score` task.
