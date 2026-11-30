# Parser agent

Turns a raw posting into structured `Job` rows and merges duplicates.

Status: built in phase 2. Code: `agent.py` (the agent and the Gemini prompt) and `dedupe.py` (pure helpers).

## Steps for a `parse` task (`payload.posting` is a `RawPosting`)

1. **Shortcut**: if the posting came with card fields (company and title, from LinkedIn jobs, Naukri or Protocol) and that job already exists, merge the sighting without an LLM call.
2. **Gemini Flash** (`extract`) returns `{is_hiring_post, jobs: [...]}`. One posting can hold several jobs, for example an alert email or a post listing roles. Per job it returns company, title, location, remote, salary, posted date, apply method, apply URL, contact email, whether it's a product role, years asked, a 3-line summary, up to 8 requirements, and the job's own slice of the text.
3. **No invented facts**: the apply URL must be one of the posting's links (then re-checked by the Safety guard), and the contact email must appear in the text. Otherwise they're dropped. For board and LinkedIn job pages, the page itself is the apply link.
4. **Hard filters** (`dedupe.drop_reason`): not a product role, an excluded company, an excluded keyword in the **title** (whole words, so "intern" doesn't match "internal"), older than `max_job_age_days`, or years asked outside `min_years_required`..`max_years_required`.
5. **Dedupe**: `dedupe_key` = company (suffixes like Pvt Ltd removed) + title (Sr → Senior, PM → Product Manager, "(Remote)" removed) + first city (Bangalore → Bengaluru, Gurgaon → Gurugram).
   - A second sighting updates the existing row (`dedupe.merge_fields`): it keeps the best apply link (company or ATS page > LinkedIn job page > job board), fills blanks, keeps the longest description and the earliest posted date. It never touches status, score, notes or documents.
6. Queues a `score` task for each new job.

The task result lists `created`, `merged` and `dropped` (with reasons), visible on the Activity page.
