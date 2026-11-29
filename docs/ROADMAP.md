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
- [ ] Anshul: accounts and keys (docs/SETUP.md), blank answers in the answer bank

## Phase 2: Find and rank

- [ ] Playwright browser with a dedicated Chrome profile, human-paced helpers
- [ ] Safety guard (Safe Browsing plus rules)
- [ ] Scout sources: LinkedIn feed posts, LinkedIn jobs, Gmail alerts, Naukri, iimjobs, Protocol Jobs
- [ ] Parser with dedupe, Scorer with weights and company tiers
- [ ] 8 AM IST schedule, Scan now (dashboard and Telegram `/scan`), daily Telegram digest

## Phase 3: Documents and outreach

- [ ] Resume tailor (Claude), cover letter, Gmail drafts with attachment, LinkedIn DM drafts, referral finder

## Phase 4: Apply and track

- [ ] Applicator with stop-and-ask, approval from phone, Bitwarden for new logins, stuck log review, Gmail status tracker
