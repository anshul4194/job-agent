"""Command line: `uv run jobagent --help`.

jobagent doctor               check setup: .env, profile, fonts, Supabase, Telegram
jobagent profile validate     check private/profile.yaml and the master resume
jobagent profile push         upload profile, resume and company tiers to Supabase
jobagent profile pull         download the Supabase profile into private/ (after phone edits)
jobagent resume render        render the master resume to output/master/
jobagent worker               run the coordinator loop (the laptop worker)
jobagent task ping|render|scan  queue a task
jobagent telegram test        send a test message
jobagent browser login        open the agents' Chrome to sign in to LinkedIn and Naukri
jobagent gmail auth           one-time Gmail sign-in (read-only)
jobagent scout try <source>   run one source now and print what it finds (nothing is saved)
jobagent link check <url>     ask the Safety guard about a link
"""

from __future__ import annotations

import logging
from pathlib import Path

import typer

from jobagent.config import (
    LOG_DIR,
    MASTER_RESUME_PATH,
    OUTPUT_DIR,
    PROFILE_PATH,
    get_settings,
)

app = typer.Typer(no_args_is_help=True, add_completion=False, help="Job Agent command line.")
profile_app = typer.Typer(no_args_is_help=True, help="Your profile, answer bank and master resume.")
resume_app = typer.Typer(no_args_is_help=True, help="Resume rendering.")
task_app = typer.Typer(no_args_is_help=True, help="Queue tasks by hand (for testing).")
telegram_app = typer.Typer(no_args_is_help=True, help="Telegram alerts.")
browser_app = typer.Typer(no_args_is_help=True, help="The agents' own Chrome profile.")
gmail_app = typer.Typer(no_args_is_help=True, help="Gmail access (read-only in phase 2).")
scout_app = typer.Typer(no_args_is_help=True, help="Try Scout sources by hand.")
link_app = typer.Typer(no_args_is_help=True, help="Safety guard.")
app.add_typer(browser_app, name="browser")
app.add_typer(gmail_app, name="gmail")
app.add_typer(scout_app, name="scout")
app.add_typer(link_app, name="link")
app.add_typer(profile_app, name="profile")
app.add_typer(resume_app, name="resume")
app.add_typer(task_app, name="task")
app.add_typer(telegram_app, name="telegram")


def quiet_http_logs() -> None:
    """httpx logs every request URL at INFO, and Telegram's URL contains the bot token.

    Keep HTTP client logs at WARNING so no token or key ever reaches worker.log.
    """
    for name in ("httpx", "httpcore", "hpack", "urllib3", "googleapiclient.discovery"):
        logging.getLogger(name).setLevel(logging.WARNING)


def _ok(msg: str) -> None:
    typer.secho(f"  OK    {msg}", fg="green")


def _warn(msg: str) -> None:
    typer.secho(f"  TODO  {msg}", fg="yellow")


def _bad(msg: str) -> None:
    typer.secho(f"  FAIL  {msg}", fg="red")


# --------------------------------------------------------------------------- doctor
@app.command()
def doctor() -> None:
    """Check setup: files, services, and the phase 2 browser, Gmail and budget."""
    from jobagent.documents.resume_pdf import FONT_DIR
    from jobagent.profile_store import load_companies, load_master_resume, load_profile

    s = get_settings()
    typer.echo("Files")
    try:
        p = load_profile()
        _ok(f"profile.yaml valid ({len(p.answers)} answers)")
        missing = p.missing_answers()
        if missing:
            _warn(f"{len(missing)} answers still blank: " + ", ".join(a.key for a in missing))
        if p.score_weights.total() != 100:
            _bad(f"score_weights add up to {p.score_weights.total()}, not 100")
    except Exception as e:  # noqa: BLE001
        _bad(f"profile.yaml: {e}")
    try:
        load_master_resume()
        _ok("master resume valid")
    except Exception as e:  # noqa: BLE001
        _bad(f"master resume: {e}")
    try:
        _ok(f"companies.yaml: {len(load_companies())} companies")
    except Exception as e:  # noqa: BLE001
        _bad(f"companies.yaml: {e}")
    fonts = sorted(f.name for f in FONT_DIR.glob("Carlito-*.ttf"))
    (_ok if len(fonts) == 4 else _bad)(f"fonts: {', '.join(fonts) or 'none'}")

    typer.echo("Services")
    if s.supabase_ready:
        try:
            from jobagent.db import get_store

            get_store().list_workers()
            _ok("Supabase reachable and schema installed")
        except Exception as e:  # noqa: BLE001
            _bad(f"Supabase: {e}")
    else:
        _warn("Supabase keys not in .env (docs/SETUP.md step 1)")
    (_ok if s.telegram_ready else _warn)(
        "Telegram configured" if s.telegram_ready else "Telegram not configured (docs/SETUP.md step 4)"
    )
    (_ok if s.gemini_api_key else _warn)(
        "Gemini key" + ("" if s.gemini_api_key else " missing (needed in phase 2)")
    )
    (_ok if s.anthropic_api_key else _warn)(
        "Anthropic key" + ("" if s.anthropic_api_key else " missing (needed in phase 3)")
    )

    typer.echo("Phase 2")
    from jobagent.browser.budget import LinkedInBudget
    from jobagent.browser.session import browser_profile_exists
    from jobagent.config import GMAIL_CLIENT_PATH, GMAIL_TOKEN_PATH

    if s.supabase_ready:
        try:
            from jobagent.db import get_store

            get_store().recent_seen_urls(1)
            _ok("migration 0002 (seen_postings) applied")
        except Exception:  # noqa: BLE001
            _bad("run supabase/migrations/0002_seen_postings.sql in the Supabase SQL editor")
    from jobagent.agents.safety_guard.guard import safe_browsing_status

    sb = safe_browsing_status()
    (_ok if sb == "ready" else _warn)(
        "Safe Browsing ready"
        if sb == "ready"
        else f"Safe Browsing {sb}: links checked by rules only (SETUP step 7)"
    )
    (_ok if browser_profile_exists() else _warn)(
        "agent browser profile exists"
        if browser_profile_exists()
        else "agent browser not set up: run `jobagent browser login` and sign in to LinkedIn"
    )
    if GMAIL_TOKEN_PATH.exists():
        _ok("Gmail signed in")
    elif GMAIL_CLIENT_PATH.exists():
        _warn("Gmail client found but not signed in: run `jobagent gmail auth`")
    else:
        _warn("Gmail client missing: docs/SETUP.md step 6, then `jobagent gmail auth`")
    b = LinkedInBudget()
    typer.echo(f"        LinkedIn today: {b.sessions} sessions, {b.views} page views")


# --------------------------------------------------------------------------- profile
@profile_app.command("validate")
def profile_validate() -> None:
    """Validate private/profile.yaml and the master resume."""
    from jobagent.profile_store import load_master_resume, load_profile

    p = load_profile()
    load_master_resume()
    typer.echo(f"Profile OK: {p.personal.first_name} {p.personal.last_name}, {len(p.answers)} answers.")
    for a in p.missing_answers():
        typer.echo(f"  blank: {a.key}  ({a.question})")


@profile_app.command("push")
def profile_push() -> None:
    """Upload profile.yaml, master.yaml and companies.yaml to Supabase."""
    from jobagent.db import get_store
    from jobagent.profile_store import load_companies, load_master_resume, load_profile

    store = get_store()
    store.save_profile(load_profile().model_dump(mode="json"), load_master_resume().model_dump(mode="json"))
    store.save_company_tiers([c.model_dump() for c in load_companies()])
    typer.echo("Pushed profile, master resume and company tiers to Supabase.")


@profile_app.command("pull")
def profile_pull() -> None:
    """Download the Supabase profile and resume into private/ (overwrites the local files)."""
    from jobagent.db import get_store
    from jobagent.profile_store import write_yaml

    row = get_store().get_profile()
    if not row:
        raise typer.Exit("No profile in Supabase yet. Run `jobagent profile push` first.")
    write_yaml(PROFILE_PATH, row["data"])
    write_yaml(MASTER_RESUME_PATH, row["resume"])
    typer.echo(f"Wrote {PROFILE_PATH} and {MASTER_RESUME_PATH}.")


# --------------------------------------------------------------------------- resume
@resume_app.command("render")
def resume_render(out: Path | None = typer.Option(None, help="Output PDF path")) -> None:
    """Render the master resume locally (no Supabase needed)."""
    from jobagent.documents.resume_pdf import page_count, render_resume
    from jobagent.profile_store import load_master_resume, load_profile

    prefix = load_profile().personal.file_prefix
    path = render_resume(load_master_resume(), out or OUTPUT_DIR / "master" / f"{prefix}_Master.pdf")
    typer.echo(f"Rendered {path} ({page_count(path)} pages).")


# --------------------------------------------------------------------------- worker
@app.command()
def worker(
    once: bool = typer.Option(False, help="Run one task and exit"),
    offline: bool = typer.Option(False, help="Use an in-memory store instead of Supabase"),
    verbose: bool = typer.Option(False, "-v", help="Debug logging"),
) -> None:
    """Run the coordinator loop on this laptop."""
    from jobagent.coordinator import Coordinator
    from jobagent.db import get_store

    LOG_DIR.mkdir(exist_ok=True)
    logging.basicConfig(
        level=logging.DEBUG if verbose else logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        handlers=[logging.StreamHandler(), logging.FileHandler(LOG_DIR / "worker.log", encoding="utf-8")],
    )
    quiet_http_logs()
    c = Coordinator(store=get_store(offline=offline))
    if once:
        row = c.run_once()
        typer.echo(f"Ran task {row['id']} ({row['type']})." if row else "Queue empty.")
    else:
        c.run_forever()


# --------------------------------------------------------------------------- tasks
@task_app.command("ping")
def task_ping() -> None:
    """Queue a ping. A running worker answers within a few seconds."""
    from jobagent.db import get_store, new_task
    from jobagent.models import TaskType

    row = get_store().enqueue(new_task(TaskType.PING, "cli"))
    typer.echo(f"Queued ping {row['id']}.")


@task_app.command("scan")
def task_scan(
    source: list[str] = typer.Option([], "--source", "-s", help="Only these sources (repeatable)"),
) -> None:
    """Queue a scan, the same as the dashboard's Scan now button."""
    from jobagent.db import get_store, new_task
    from jobagent.models import TaskType

    payload = {"sources": source} if source else {}
    row = get_store().enqueue(new_task(TaskType.SCAN, "cli", **payload))
    typer.echo(f"Queued scan {row['id']}.")


@task_app.command("render")
def task_render() -> None:
    """Queue a master-resume render (the same thing the dashboard button does)."""
    from jobagent.db import get_store, new_task
    from jobagent.models import TaskType

    row = get_store().enqueue(new_task(TaskType.RENDER_RESUME, "cli"))
    typer.echo(f"Queued render {row['id']}.")


# --------------------------------------------------------------------------- telegram
@telegram_app.command("test")
def telegram_test() -> None:
    """Send a test message to your Telegram chat."""
    from jobagent.notify import telegram

    sent = telegram.send("Job Agent: Telegram is connected.")
    typer.echo("Sent." if sent else "Not sent: check TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID in .env.")


# --------------------------------------------------------------------------- browser
@browser_app.command("login")
def browser_login(
    url: list[str] = typer.Option(
        [
            "https://www.linkedin.com/login",
            "https://www.naukri.com/nlogin/login",
            "https://www.iimjobs.com/",
            "https://app.protocoljobs.ai/dashboard",
        ],
        "--url",
        help="Pages to open (repeatable)",
    ),
) -> None:
    """Open the agents' Chrome so you can sign in. Close the window when done.

    This is plain Chrome, not driven by Playwright, so "Sign in with Google" works
    (Google refuses sign-in in automated browsers). Scans reuse the saved sessions.
    """
    import subprocess

    from jobagent.browser.session import chrome_executable
    from jobagent.config import BROWSER_PROFILE_DIR

    exe = chrome_executable()
    if exe is None:
        raise typer.Exit("Google Chrome not found. Install it, or set BROWSER_CHANNEL= to use Chromium.")
    BROWSER_PROFILE_DIR.mkdir(exist_ok=True)
    typer.echo("Sign in to each site in the Chrome window that opens (Google sign-in is fine).")
    typer.echo("Don't run a scan meanwhile. Close the window when you're done.")
    subprocess.run(
        [exe, f"--user-data-dir={BROWSER_PROFILE_DIR}", "--no-first-run", "--new-window", *url],
        check=False,
    )
    typer.echo("Saved. The agents will use these sign-ins.")


# --------------------------------------------------------------------------- gmail
@gmail_app.command("auth")
def gmail_auth() -> None:
    """One-time Gmail sign-in (read-only). Opens your browser."""
    from jobagent import gmail

    gmail.authorize()
    typer.echo("Gmail signed in (read-only).")


# --------------------------------------------------------------------------- scout
@scout_app.command("try")
def scout_try(
    source: str = typer.Argument(
        ..., help="linkedin_posts, linkedin_jobs, gmail, naukri, iimjobs, protocoljobs"
    ),
    show: int = typer.Option(5, help="How many postings to print"),
) -> None:
    """Run one source now and print what it finds. Nothing is saved or queued.

    LinkedIn sources do count against today's LinkedIn budget.
    """
    from jobagent.agents.base import AgentContext
    from jobagent.agents.scout.sources import SOURCES, ScanSession
    from jobagent.db import MemoryStore, get_store
    from jobagent.profile_store import current_profile_and_resume

    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    quiet_http_logs()
    if source not in SOURCES:
        raise typer.BadParameter(f"choose one of {', '.join(SOURCES)}")
    real = get_store()
    profile, _ = current_profile_and_resume(real)
    scratch = MemoryStore()
    ctx = AgentContext(store=scratch, settings=get_settings(), worker="cli")
    try:
        known = real.recent_seen_urls()
    except Exception:  # noqa: BLE001 - migration 0002 not applied yet: treat everything as new
        known = set()
    scan = ScanSession(ctx, profile, known_urls=known)
    try:
        found = SOURCES[source].collect(scan)
    finally:
        scan.close()
    typer.echo(f"{len(found)} new postings from {source}.")
    for p in found[:show]:
        typer.echo("-" * 80)
        typer.echo(f"{p.source_url}")
        typer.echo(f"  hints: {p.company} | {p.title} | {p.location} | posted {p.posted_at}")
        typer.echo(f"  links: {p.urls[:5]}")
        typer.echo("  " + p.text[:800].replace(chr(10), chr(10) + "  "))
    for e in scratch.list_events():
        typer.echo(f"[{e['kind']}] {e['agent']}: {e['message']} {e.get('url') or ''}")


# --------------------------------------------------------------------------- link
@link_app.command("check")
def link_check(url: str) -> None:
    """Ask the Safety guard about one link (rules, short-link expansion, Safe Browsing)."""
    from jobagent.agents.safety_guard.guard import check_url, safe_browsing_status

    v = check_url(url)
    if v.ok:
        typer.secho(f"OK  {v.url}" + ("  (known job site)" if v.known_good else ""), fg="green")
    else:
        typer.secho(f"BLOCKED  {v.reason}", fg="red")
    status = safe_browsing_status()
    typer.echo(
        "Safe Browsing: "
        + ("reachable" if status == "ready" else f"{status} (links are checked by rules only)")
    )


if __name__ == "__main__":
    app()
