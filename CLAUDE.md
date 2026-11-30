# CLAUDE.md

Context for Claude Code working in this repo. Read this first, then the README of the agent you're changing.

## What this is

A personal, single-user job search assistant for Anshul Kandari (Product Manager, 8+ years, based in Mumbai). Every morning it finds new PM roles, ranks them, and does all the work up to the Submit button. **Anshul decides what gets tailored, applied to and sent.** The full plan is in `docs/ARCHITECTURE.md`; what's built is tracked in `docs/ROADMAP.md`.

## Hard rules (never break these)

1. **Never submit an application without approval.** Only a `submit` task (created by the dashboard's Approve button) may click a final submit button.
2. **Never send email, DMs or connection requests.** Gmail access is read-only plus compose for *drafts*. No code calls a send endpoint.
3. **Never guess an answer on a form.** If the answer bank has no confident value, raise `NeedsUser`. A blank answer (`value: null`) means "ask".
4. **Never invent resume facts.** Tailoring may reword and reorder. It must not add numbers, employers, titles, dates or skills that aren't in the master resume.
5. **Never open a link or file the Safety guard hasn't cleared.**
6. **Never commit personal data or secrets.** `private/`, `.env`, `.streamlit/secrets.toml` and `browser-profile/` are git-ignored. Keep them that way.
7. **LinkedIn budget:** at most 2 sessions a day, about 60 page views in total, human-paced. Stop on any security check.

## Commands (Windows PowerShell or any shell, from the repo root)

```
uv sync                                   # install / update dependencies
uv run jobagent doctor                    # check setup
uv run jobagent profile push              # private/*.yaml -> Supabase
uv run jobagent profile pull              # Supabase -> private/*.yaml
uv run jobagent resume render             # master resume -> output/master/
uv run jobagent worker                    # run the laptop worker (Ctrl+C to stop)
uv run jobagent worker --once --offline   # one task against an in-memory store
uv run jobagent task scan [-s naukri]     # queue a scan (all sources, or some)
uv run jobagent scout try <source>       # run one source now, print results, save nothing
uv run jobagent browser login            # sign the agents' Chrome in to LinkedIn / Naukri
uv run jobagent gmail auth               # one-time Gmail sign-in (read-only)
uv run jobagent link check <url>         # Safety guard verdict for one link
uv run streamlit run dashboard/app.py     # dashboard on http://localhost:8501
uv run pytest                             # tests
uv run ruff check --fix && uv run ruff format   # lint + format
```

Run the dashboard locally without Google sign-in: `$env:ALLOW_NO_AUTH="1"` (PowerShell) first.

## How the code fits together

```
dashboard/app.py ─┐                    ┌─> agents/<name>/agent.py  (one job each)
Telegram (ph. 2) ─┼─> tasks table ─────┤
8 AM schedule ────┘   (Supabase)       └─ coordinator.py claims a task, routes it by TaskType,
                                          records done / failed / needs_user
```

- `src/jobagent/models.py`: every shared data type (Resume, Profile, Job, Task, Event, enums). Change data shapes here first.
- `src/jobagent/db.py`: the only module that talks to Supabase. `SupabaseStore` and `MemoryStore` have the same methods; tests use `MemoryStore`.
- `src/jobagent/coordinator.py`: the worker loop. Retries errors up to 3 times; `NotBuiltYet` never retries; `NeedsUser` logs a `stuck` event and pings Telegram.
- `src/jobagent/agents/`: one folder per agent with `agent.py` and `README.md`. Registry in `agents/__init__.py`. Agents never call each other; they return follow-up tasks in `AgentResult.next_tasks`.
- `src/jobagent/documents/resume_pdf.py`: rebuilds Anshul's original resume layout exactly (ReportLab + Carlito font). `tests/test_resume_pdf.py` checks every line against `private/resume/original.pdf`.
- `src/jobagent/documents/naming.py`: file names, `Anshul_Kandari_PM_{Company}.pdf`, then `_2`, `_3`.
- `src/jobagent/profile_store.py`: loads `private/profile.yaml`, `private/resume/master.yaml`, `config/companies.yaml`.
- `supabase/migrations/`: SQL, applied by hand in the Supabase SQL editor, in order. Never edit an applied migration; add a new numbered file.
- `dashboard/app.py`: Streamlit, four pages (Jobs, Profile, Companies, Activity). Buttons only queue tasks.
- `src/jobagent/browser/`: the agents' Chrome. `AgentBrowser.goto` is the only way to load a page: it runs the Safety guard, charges the LinkedIn budget and stops on security checks.
- `src/jobagent/llm.py`: `gemini_json(prompt, Model)`, paced for the free tier. Agents call the LLM through a module-level function (`extract`, `rate`) that tests monkeypatch.
- `src/jobagent/schedule.py`, `notify/commands.py`: the 8 AM scan and Telegram commands, run by the worker every 30 s.

## Adding or changing an agent

1. Work in `src/jobagent/agents/<name>/`. Keep the README's "Status" and design notes current.
2. Subclass `Agent`, set `name`, `handles` (TaskTypes) and `phase`, implement `run(task, ctx) -> AgentResult`.
3. Register it in `agents/__init__.py` (`ALL_AGENTS`). Each TaskType must map to exactly one agent; `tests/test_coordinator.py` checks this.
4. Raise `NeedsUser(question, url=..., screenshot_path=...)` whenever a human is needed. Raise `NotBuiltYet` for unfinished paths.
5. Log with `ctx.log(self.name, message, kind=EventKind..., task=task)`. Use `EventKind.SECURITY` for anything the Safety guard blocks.
6. Add tests using the `store` fixture (a `MemoryStore`; `pstore` adds a synthetic profile). Network, browser and LLM calls must be behind a small function you can monkeypatch. `tests/conftest.py` seals every test off from the browser, Gemini, Telegram, Gmail and HTTP; a test that reaches one fails with `OutsideWorld`. Keep it that way: a test once opened the real LinkedIn.

## Conventions

- Python 3.12, type hints everywhere, pydantic models at every boundary (DB rows, YAML, LLM JSON).
- Models: Gemini Flash (free tier) for bulk work (parse, score, track). Claude Sonnet for writing (resumes, cover letters, DMs) and reading forms. Ask for JSON and validate it with a pydantic model.
- Times are stored in UTC. Anshul is in India (IST, UTC+5:30): show times in IST.
- Keep each agent's README in sync with its code. It's the first thing a new session reads.
- Small, readable functions over frameworks. No LangChain, LangGraph or CrewAI.
