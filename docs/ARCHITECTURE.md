# Architecture

## In one paragraph

A Streamlit dashboard (phone and laptop, behind Google sign-in) and a worker on the laptop share one Supabase project. The dashboard, a Telegram bot and an 8 AM schedule never do work themselves: they add rows to the `tasks` table. The worker's coordinator claims one task at a time, hands it to the agent registered for that task type, and writes back the result. Agents never call each other; an agent that wants more work done returns follow-up tasks. When an agent needs Anshul (CAPTCHA, unknown field, login), it stops, logs a `stuck` event and sends a Telegram alert.

```
┌───────────────┐  ┌───────────────┐  ┌───────────────┐
│  Dashboard    │  │ Telegram bot  │  │ 8 AM schedule │
│ phone/laptop  │  │ /scan, alerts │  │     (IST)     │
└──────┬────────┘  └──────┬────────┘  └──────┬────────┘
       └──────────────────┼──────────────────┘
                          ▼  add task rows
┌──────────────────────────────────────────────────────┐
│ Supabase: profile, company_tiers, jobs, tasks,       │
│ events, workers  +  Storage bucket "documents"       │
└──────────────┬───────────────────────▲───────────────┘
        claim  │                       │ results, events
┌──────────────▼───────────────────────┴───────────────┐
│ Worker on the laptop (coordinator.py)                │
│  every scan:  Scout → Safety guard → Parser → Scorer │
│               Tracker                                │
│  on click:    Resume tailor, Cover letter,           │
│               Applicator, Outreach                   │
└──────────────────────────┬───────────────────────────┘
                           ▼
 LinkedIn, Naukri, iimjobs, Protocol Jobs, Gmail, Gemini, Claude, Bitwarden
```

## Agents

| Agent | Task types | Phase | Model or tool |
| --- | --- | --- | --- |
| system (built-in) | `ping` | 1 | none |
| Resume tailor | `render_resume`, `tailor` | 1, 3 | ReportLab, Claude Sonnet |
| Scout | `scan` | 2 | Playwright, Gmail API |
| Safety guard | library, no tasks | 2 | Google Safe Browsing, rules |
| Parser | `parse` | 2 | Gemini Flash |
| Scorer | `score` | 2 | Gemini Flash |
| Digest | `digest` | 2 | Telegram |
| Cover letter | `cover_letter` | 3 | Claude Sonnet |
| Outreach | `outreach`, `find_referrals` | 3 | Gmail API (drafts), Playwright, Claude |
| Applicator | `apply`, `submit` | 4 | Playwright, Claude, Bitwarden CLI |
| Tracker | `track` | 4 | Gmail API, Gemini Flash |

Each agent's folder README has its detailed design.

## Typical flows

**Daily scan (phase 2).** 8 AM IST (or the first worker check after it): the worker queues `scan` → Scout visits each source and queues one `parse` per posting (links checked by the Safety guard first, URLs remembered in `seen_postings`), then one `digest` → Parser structures each posting, drops what breaks your filters, merges duplicates, queues `score` → Scorer writes score and reason → `digest` waits until parsing and scoring are done, then Telegram gets the top 10. The Jobs table shows the ranked list.

**Scan now.** The dashboard button, Telegram `/scan` and `jobagent task scan` all queue the same `scan` task. The worker reads Telegram commands every 30 seconds.

**Apply (phase 4).** Anshul clicks Apply → `apply` task → Applicator fills the form; on anything unclear it raises `NeedsUser` (job status "Needs you", Telegram alert) → when complete, job status "Ready to submit" with screenshots → Anshul taps Approve → `submit` task → Applicator re-checks the page and submits → "Applied".

## Task states

`queued` → `running` → `done` | `failed` | `needs_user`

- `failed` from an exception is re-queued until 3 attempts, then left failed with a Telegram alert.
- `failed` from `NotBuiltYet` (a later-phase feature) never retries.
- `needs_user` waits for Anshul. The `events` row (`kind = stuck`) has the question, URL and screenshot. Stuck events double as the improvement backlog.

## Data

See `supabase/migrations/0001_init.sql` for the exact schema.

| Table | What's in it |
| --- | --- |
| `profile` | One row: profile JSON (personal, preferences, weights, answer bank) and master resume JSON |
| `company_tiers` | Company name, tier 1 to 3, aliases |
| `jobs` | One row per job (deduplicated by `dedupe_key`): details, score, status, document paths |
| `tasks` | The queue. `claim_next_task()` hands each task to exactly one worker (`for update skip locked`) |
| `events` | Log: `info`, `stuck`, `security`, `error` |
| `workers` | Heartbeat, so the dashboard can show "laptop online" |
| `seen_postings` | Every posting URL the Scout has handed on, so later scans skip it (migration 0002) |

Storage bucket `documents` (private): `resumes/master/`, later `resumes/<job>/`, `cover_letters/`, `screenshots/`.

Security: Row Level Security is on with no policies, so only the secret key (in `.env` and the dashboard's private secrets) can read anything. The dashboard checks Google sign-in against an allow-list of emails.

## Why these choices

- **A task table, not a framework.** Phone and laptop coordinate through the database, every step is visible on the Activity page, and each agent stays a plain Python class that is easy to debug in VS Code.
- **Supabase.** Free Postgres, file storage and an API in one place, reachable from both the hosted dashboard and the laptop.
- **Streamlit.** All-Python dashboard with an Excel-like editable table. Free hosting on Streamlit Community Cloud. It sleeps when unused, so the first open of the day takes about 30 seconds.
- **Playwright with a dedicated Chrome profile.** Keeps sign-ins between runs and behaves like a normal browser. A Python app can't drive the Claude Chrome extension.
- **Bitwarden for new site logins.** Free, works on phone and laptop with autofill, and has a CLI the Applicator can write to.
