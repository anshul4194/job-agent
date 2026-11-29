"""Resume tailor agent. See README.md in this folder.

Phase 1: `render_resume` renders the master resume and uploads it.
Phase 3 adds the `tailor` task (JD-specific edits by Claude).
"""

from __future__ import annotations

from jobagent.agents.base import Agent, AgentContext, AgentResult
from jobagent.config import OUTPUT_DIR
from jobagent.documents.resume_pdf import page_count, render_resume
from jobagent.models import EventKind, Profile, Resume, Task, TaskType
from jobagent.profile_store import load_master_resume, load_profile

EXPECTED_PAGES = 2


def current_profile_and_resume(ctx: AgentContext) -> tuple[Profile, Resume]:
    """Supabase copy when there is one (edited from the dashboard), else the local YAML."""
    row = ctx.store.get_profile()
    if row:
        return Profile(**row["data"]), Resume(**row["resume"])
    return load_profile(), load_master_resume()


class ResumeTailorAgent(Agent):
    name = "resume_tailor"
    handles = (TaskType.RENDER_RESUME, TaskType.TAILOR)
    phase = 1

    def run(self, task: Task, ctx: AgentContext) -> AgentResult:
        if task.type == TaskType.TAILOR:
            from jobagent.agents.base import NotBuiltYet

            raise NotBuiltYet("Tailoring for a job arrives in phase 3.")

        profile, resume = current_profile_and_resume(ctx)
        file_name = f"{profile.personal.file_prefix}_Master.pdf"
        local = render_resume(resume, OUTPUT_DIR / "master" / file_name)
        pages = page_count(local)
        if pages != EXPECTED_PAGES:
            ctx.log(
                self.name,
                f"Master resume is {pages} pages, expected {EXPECTED_PAGES}.",
                kind=EventKind.ERROR,
                task=task,
            )
        remote = ctx.store.upload_file(local, f"resumes/master/{file_name}")
        return AgentResult(data={"path": remote, "pages": pages, "local_path": str(local)})
