"""Command line: `uv run jobagent --help`.

jobagent doctor               check setup: .env, profile, fonts, Supabase, Telegram
jobagent profile validate     check private/profile.yaml and the master resume
jobagent profile push         upload profile, resume and company tiers to Supabase
jobagent profile pull         download the Supabase profile into private/ (after phone edits)
jobagent resume render        render the master resume to output/master/
jobagent worker               run the coordinator loop (the laptop worker)
jobagent task ping|render     queue a test task
jobagent telegram test        send a test message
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
app.add_typer(profile_app, name="profile")
app.add_typer(resume_app, name="resume")
app.add_typer(task_app, name="task")
app.add_typer(telegram_app, name="telegram")


def _ok(msg: str) -> None:
    typer.secho(f"  OK    {msg}", fg="green")


def _warn(msg: str) -> None:
    typer.secho(f"  TODO  {msg}", fg="yellow")


def _bad(msg: str) -> None:
    typer.secho(f"  FAIL  {msg}", fg="red")


# --------------------------------------------------------------------------- doctor
@app.command()
def doctor() -> None:
    """Check that everything phase 1 needs is in place."""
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


if __name__ == "__main__":
    app()
