# Job Agent

A personal multi-agent assistant that finds relevant Product Manager jobs every morning, ranks them, tailors your resume, drafts outreach and fills applications, and **never submits or sends anything without your approval**.

- **Dashboard** (phone and laptop, Google sign-in): a ranked job table with status, apply links, scores, tailored resumes, and buttons for every action.
- **Worker** (your laptop): nine agents that share one task queue in Supabase.
- **Alerts**: Telegram, for the daily list and whenever an agent needs you.

Status: **phase 2 of 4 built** (find and rank: Scout, Safety guard, Parser, Scorer, daily digest). First live runs pending. See [docs/ROADMAP.md](docs/ROADMAP.md).

## Quick start

```powershell
cd C:\Projects\job-agent
powershell -ExecutionPolicy Bypass -File scripts\setup.ps1   # installs everything, runs checks
uv run jobagent resume render                               # renders your master resume
```

Then follow [docs/SETUP.md](docs/SETUP.md) for Supabase, Telegram and the online dashboard.

## Everyday use

| You want to | Do this |
| --- | --- |
| Start the worker | `uv run jobagent worker` (or install autostart: `scripts\install-autostart.ps1`) |
| Open the dashboard locally | `uv run streamlit run dashboard/app.py` |
| Check that everything is set up | `uv run jobagent doctor` |
| Change preferences or answers | Dashboard > Profile, or edit `private/profile.yaml` then `uv run jobagent profile push` |
| Bring phone edits back to the YAML files | `uv run jobagent profile pull` |
| Edit your master resume | `private/resume/master.yaml`, then `uv run jobagent profile push` |
| Scan for jobs now | Dashboard > Scan now, Telegram `/scan`, or `uv run jobagent task scan` |
| See what one source finds | `uv run jobagent scout try naukri` (nothing is saved) |
| Sign the agents' Chrome in again | `uv run jobagent browser login` |
| Run the tests | `uv run pytest` |

## Repo layout

```
job-agent/
├── CLAUDE.md                 context and rules for Claude Code (read first)
├── README.md                 this file
├── pyproject.toml            dependencies (uv)
├── .env.example              keys and settings template (copy to .env)
├── assets/fonts/             Carlito, the resume font (OFL licence)
├── config/companies.yaml     company tier list (editable)
├── dashboard/app.py          Streamlit dashboard
├── docs/
│   ├── ARCHITECTURE.md       how the parts fit, data model, flows
│   ├── SETUP.md              one-time setup, step by step
│   └── ROADMAP.md            phases and what's built
├── examples/                 anonymised copies of the private files
├── private/                  YOUR data, git-ignored (profile, master resume, original PDF)
├── scripts/                  Windows setup and autostart
├── src/jobagent/
│   ├── models.py             all shared data types
│   ├── db.py                 Supabase access (+ in-memory twin for tests)
│   ├── coordinator.py        the worker loop
│   ├── cli.py                `jobagent` command
│   ├── config.py             settings and paths
│   ├── profile_store.py      load profile, resume, company tiers
│   ├── documents/            resume PDF renderer, file naming
│   ├── notify/telegram.py    alerts
│   └── agents/               one folder per agent, each with a README
│       ├── scout/  safety_guard/  parser/  scorer/  tracker/
│       └── resume_tailor/  cover_letter/  applicator/  outreach/
├── supabase/migrations/      database schema (run in the Supabase SQL editor)
└── tests/
```

## Working on it with Claude Code

Open the folder in VS Code and start Claude Code. `CLAUDE.md` gives it the rules and the map. To improve one agent, point it at that agent's folder, for example "improve `src/jobagent/agents/scorer`", and it will read the agent's README first.
