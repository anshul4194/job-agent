# Roadmap

Four phases. Each ends with something Anshul can test before the next starts.

## Phase 1: Foundation and profile (built)

- [x] Repo layout, CLAUDE.md, README, architecture and setup docs, one README per agent
- [x] Data models (`models.py`) and the data layer (`db.py`: Supabase plus an in-memory twin)
- [x] Supabase schema: profile, company_tiers, jobs, tasks (queue with an atomic claim), events, workers, private Storage bucket
- [x] Coordinator worker loop: heartbeat, claim, route, retry, `needs_user`, Telegram alerts
- [x] Profile store: `private/profile.yaml` (preferences, score weights, answer bank) and `config/companies.yaml`
- [x] Resume renderer that rebuilds the original PDF line for line
- [x] Dashboard: Google sign-in, Jobs table (edit status and notes, Excel export, add by hand), Profile (answer bank, preferences, weights, render resume), Companies, Activity
- [x] Command line (`jobagent doctor`, `profile push/pull`, `resume render`, `worker`, `task`, `telegram test`)
- [x] Windows scripts: `setup.ps1`, `install-autostart.ps1`
- [x] Anshul: accounts and keys (docs/SETUP.md), blank answers in the answer bank

## Phase 2: Find and rank (built, first live runs pending)

- [x] Playwright browser with a dedicated Chrome profile (`browser-profile/`), human-paced helpers, LinkedIn daily budget, security-check and sign-in detection (`src/jobagent/browser/`)
- [x] Safety guard: rules, short-link expansion, look-alike domains, file types, Google Safe Browsing
- [x] Scout sources: LinkedIn posts (content search), LinkedIn jobs, Gmail alerts, Naukri, iimjobs, Protocol Jobs; `seen_postings` table so nothing is parsed twice
- [x] Parser (Gemini Flash) with hard filters and dedupe/merge; Scorer with weights, company tiers and a traceable reason
- [x] 8 AM IST schedule (catches up if the laptop was asleep), Scan now on the dashboard, Telegram `/scan`, `/status`, `/top`, daily Telegram digest
- [x] `jobagent browser login`, `gmail auth`, `scout try <source>`, `link check <url>`, `task scan`
- [ ] Anshul: run migration 0002, sign in with `jobagent browser login`, `jobagent gmail auth` (docs/SETUP.md step 7)
- [ ] First live run of each source with `jobagent scout try`; tune LinkedIn selectors (not yet run against a signed-in account)
- [ ] Dashboard: edit the `scout:` settings on the Profile page (for now, edit `private/profile.yaml` and push)

## Phase 3: Documents and outreach

- [ ] Resume tailor (Claude), cover letter, Gmail drafts with attachment, LinkedIn DM drafts, referral finder

## Phase 4: Apply and track

- [ ] Applicator with stop-and-ask, approval from phone, Bitwarden for new logins, stuck log review, Gmail status tracker
