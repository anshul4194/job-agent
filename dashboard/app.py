"""Job Agent dashboard (Streamlit). Works on phone and laptop.

Run locally:   uv run streamlit run dashboard/app.py
Hosted:        Streamlit Community Cloud, entry point dashboard/app.py (docs/SETUP.md step 5)

The dashboard never does agent work itself. Buttons add rows to the `tasks`
table and the laptop worker picks them up. Everything here is read from and
written to Supabase through `jobagent.db`.

Pages: Jobs, Profile, Companies, Activity.
"""

from __future__ import annotations

import io
import os
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pandas as pd
import streamlit as st

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from jobagent.db import Store, SupabaseStore, get_store, new_task  # noqa: E402
from jobagent.models import (  # noqa: E402
    ApplyMethod,
    Job,
    JobSource,
    JobStatus,
    Profile,
    Resume,
    TaskType,
)

st.set_page_config(page_title="Job Agent", page_icon="💼", layout="wide")


# --------------------------------------------------------------------------- auth
def _secret(section: str, key: str, default=None):
    try:
        return st.secrets[section][key]
    except Exception:  # noqa: BLE001 - no secrets file locally
        return default


def require_login() -> None:
    """Google sign-in, limited to the emails in [app].allowed_emails.

    With no [auth] secrets, the app only opens if ALLOW_NO_AUTH=1 (local use).
    """
    auth_configured = _secret("auth", "client_id") is not None
    if not auth_configured:
        if os.environ.get("ALLOW_NO_AUTH") == "1":
            st.caption("Local mode: Google sign-in is off.")
            return
        st.error("Google sign-in isn't configured. See docs/SETUP.md, step 5.")
        st.stop()
    if not st.user.is_logged_in:
        st.title("Job Agent")
        st.button("Sign in with Google", on_click=st.login, type="primary")
        st.stop()
    allowed = [e.lower() for e in _secret("app", "allowed_emails", [])]
    if (st.user.email or "").lower() not in allowed:
        st.error(f"{st.user.email} is not allowed to use this dashboard.")
        st.button("Sign out", on_click=st.logout)
        st.stop()


@st.cache_resource
def store() -> Store:
    url, key = _secret("app", "supabase_url"), _secret("app", "supabase_key")
    if url and key:
        return SupabaseStore(url, key)
    return get_store()  # .env when run locally


# --------------------------------------------------------------------------- helpers
def worker_status() -> str:
    workers = store().list_workers()
    if not workers:
        return "🔴 Laptop worker has never connected"
    w = max(workers, key=lambda r: r["last_seen"])
    seen = datetime.fromisoformat(w["last_seen"].replace("Z", "+00:00"))
    mins = (datetime.now(UTC) - seen).total_seconds() / 60
    if mins < 2:
        return f"🟢 Laptop online ({w['name']})"
    return f"🔴 Laptop offline, last seen {int(mins)} min ago. Tasks wait in the queue."


def queue(task_type: TaskType, job_id: str | None = None, **payload) -> None:
    store().enqueue(new_task(task_type, "dashboard", job_id=job_id, **payload))
    st.toast("Queued. Your laptop will pick it up.")


def _ist(iso: str | None) -> str:
    if not iso:
        return ""
    t = datetime.fromisoformat(iso.replace("Z", "+00:00")) + timedelta(hours=5, minutes=30)
    return f"{t:%d %b %H:%M} IST"


def load_profile_row() -> tuple[Profile, Resume] | None:
    row = store().get_profile()
    if not row:
        return None
    return Profile(**row["data"]), Resume(**row["resume"])


# --------------------------------------------------------------------------- pages
JOB_COLUMNS = [
    "score",
    "company",
    "title",
    "location",
    "status",
    "posted_at",
    "apply_url",
    "source",
    "company_tier",
    "score_reason",
    "summary",
    "resume_path",
    "cover_letter_path",
    "notes",
    "id",
]


def page_jobs() -> None:
    st.header("Jobs")
    st.caption(worker_status())
    jobs = store().list_jobs()

    count = lambda status: sum(j["status"] == status.value for j in jobs)  # noqa: E731
    st.markdown(
        f"**{len(jobs)}** jobs · **{count(JobStatus.NEW)}** new · "
        f"**{count(JobStatus.APPLIED)}** applied · **{count(JobStatus.NEEDS_YOU)}** need you"
    )

    b1, b2 = st.columns(2)
    if b1.button(
        "Scan now", help="Find new jobs now. The list arrives on Telegram.", use_container_width=True
    ):
        queue(TaskType.SCAN)
    last = next((t for t in store().list_tasks(50) if t["type"] == TaskType.SCAN.value), None)
    if last:
        st.caption(
            f"Last scan: {last['state']}, requested {_ist(last['created_at'])} by {last['requested_by']}"
        )

    if not jobs:
        st.info("No jobs yet. Press Scan now, or wait for the 8 AM scan. You can also add one by hand below.")
    else:
        df = pd.DataFrame(jobs)
        for col in JOB_COLUMNS:
            if col not in df:
                df[col] = None
        df = df[JOB_COLUMNS]
        statuses = st.multiselect("Status", [s.value for s in JobStatus], default=[])
        if statuses:
            df = df[df["status"].isin(statuses)]
        edited = st.data_editor(
            df,
            hide_index=True,
            use_container_width=True,
            disabled=[c for c in JOB_COLUMNS if c not in ("status", "notes")],
            column_config={
                "score": st.column_config.ProgressColumn("Score", min_value=0, max_value=100, format="%d"),
                "status": st.column_config.SelectboxColumn("Status", options=[s.value for s in JobStatus]),
                "apply_url": st.column_config.LinkColumn("Apply", display_text="Open"),
                "posted_at": st.column_config.DatetimeColumn("Posted", format="D MMM"),
                "id": None,
            },
            key="jobs_editor",
        )
        changed = edited[
            (edited["status"] != df["status"]) | (edited["notes"].fillna("") != df["notes"].fillna(""))
        ]
        if len(changed) and st.button(f"Save {len(changed)} change(s)", type="primary"):
            for _, r in changed.iterrows():
                store().update_job(r["id"], {"status": r["status"], "notes": r["notes"]})
            st.rerun()

        buf = io.BytesIO()
        pd.DataFrame(jobs).to_excel(buf, index=False)
        b2.download_button("Download Excel", buf.getvalue(), "jobs.xlsx", use_container_width=True)

    with st.expander("Add a job by hand"):
        with st.form("add_job", clear_on_submit=True):
            company = st.text_input("Company")
            title = st.text_input("Title")
            location = st.text_input("Location")
            url = st.text_input("Apply link")
            jd = st.text_area("Job description")
            if st.form_submit_button("Add") and company and title:
                store().upsert_job(
                    Job(
                        dedupe_key=f"manual:{company.lower()}:{title.lower()}:{location.lower()}",
                        source=JobSource.MANUAL,
                        company=company,
                        title=title,
                        location=location or None,
                        apply_method=ApplyMethod.APPLY_LINK if url else ApplyMethod.UNKNOWN,
                        apply_url=url or None,
                        jd_text=jd or None,
                        posted_at=datetime.now(UTC),
                    )
                )
                st.rerun()


def page_profile() -> None:
    st.header("Profile")
    loaded = load_profile_row()
    if not loaded:
        st.warning("No profile in Supabase yet. On your laptop run: `uv run jobagent profile push`")
        return
    profile, resume = loaded

    missing = profile.missing_answers()
    if missing:
        st.warning(f"{len(missing)} answers are blank. The applicator will stop and ask for these.")

    st.subheader("Answer bank")
    answers = pd.DataFrame([a.model_dump() for a in profile.answers])
    edited = st.data_editor(
        answers[["question", "value", "key"]],
        hide_index=True,
        use_container_width=True,
        disabled=["question", "key"],
        column_config={"key": None, "value": st.column_config.TextColumn("Your answer", width="large")},
        key="answers_editor",
    )

    st.subheader("Preferences")
    p = profile.preferences
    titles = st.text_area("Target titles (one per line)", "\n".join(p.target_titles))
    india = st.text_input("Indian cities (comma separated)", ", ".join(p.locations_india))
    abroad = st.text_input("Countries abroad (comma separated)", ", ".join(p.locations_abroad))
    c1, c2, c3 = st.columns(3)
    min_sal = c1.number_input("Salary floor, INR LPA", value=float(p.min_salary_inr_lpa or 0), step=1.0)
    max_age = c2.number_input("Ignore jobs older than (days)", value=p.max_job_age_days, step=1)
    remote = c3.checkbox("Remote is fine", value=p.remote_ok)
    excl_co = st.text_input("Never show these companies", ", ".join(p.exclude_companies))
    excl_kw = st.text_input("Skip titles containing", ", ".join(p.exclude_keywords))

    st.subheader("Score weights (must total 100)")
    w = profile.score_weights.model_dump()
    cols = st.columns(len(w))
    new_w = {
        k: cols[i].number_input(k.replace("_", " ").title(), value=v, step=1, min_value=0)
        for i, (k, v) in enumerate(w.items())
    }
    total = sum(new_w.values())
    st.caption(f"Total: {total}")

    if st.button("Save profile", type="primary", disabled=total != 100):
        split = lambda s: [x.strip() for x in s.split(",") if x.strip()]  # noqa: E731
        values = dict(zip(edited["key"], edited["value"], strict=True))
        for a in profile.answers:
            v = values.get(a.key)
            a.value = (
                None if v is None or (isinstance(v, float) and pd.isna(v)) or str(v).strip() == "" else str(v)
            )
        profile.preferences = p.model_copy(
            update=dict(
                target_titles=[t.strip() for t in titles.splitlines() if t.strip()],
                locations_india=split(india),
                locations_abroad=split(abroad),
                min_salary_inr_lpa=min_sal,
                max_job_age_days=int(max_age),
                remote_ok=remote,
                exclude_companies=split(excl_co),
                exclude_keywords=split(excl_kw),
            )
        )
        profile.score_weights = profile.score_weights.model_copy(update=new_w)
        store().save_profile(profile.model_dump(mode="json"), resume.model_dump(mode="json"))
        st.success("Saved. Run `uv run jobagent profile pull` on your laptop to update the local copy.")

    st.subheader("Master resume")
    c1, c2 = st.columns(2)
    if c1.button("Render on laptop", use_container_width=True):
        queue(TaskType.RENDER_RESUME)
    name = f"{profile.personal.file_prefix}_Master.pdf"
    try:
        if name in store().list_files("resumes/master"):
            c2.download_button(
                "Download PDF",
                store().download_file(f"resumes/master/{name}"),
                name,
                mime="application/pdf",
                use_container_width=True,
            )
        else:
            c2.caption("Not rendered yet.")
    except Exception as e:  # noqa: BLE001
        c2.caption(f"Couldn't list files: {e}")


def page_companies() -> None:
    st.header("Company tiers")
    st.caption("Tier 1 = 10 points, tier 2 = 7, tier 3 = 4, unlisted = 2 (Scorer, phase 2).")
    rows = store().get_company_tiers()
    df = pd.DataFrame(rows or [], columns=["name", "tier", "aliases"])
    df["aliases"] = df["aliases"].apply(lambda a: ", ".join(a) if isinstance(a, list) else (a or ""))
    edited = st.data_editor(
        df,
        num_rows="dynamic",
        hide_index=True,
        use_container_width=True,
        column_config={"tier": st.column_config.SelectboxColumn("Tier", options=[1, 2, 3], required=True)},
        key="tiers_editor",
    )
    if st.button("Save companies", type="primary"):
        out = []
        for _, r in edited.dropna(subset=["name"]).iterrows():
            aliases = [a.strip() for a in str(r["aliases"] or "").split(",") if a.strip()]
            out.append({"name": str(r["name"]).strip(), "tier": int(r["tier"]), "aliases": aliases})
        store().save_company_tiers(out)
        st.success(f"Saved {len(out)} companies.")


def page_activity() -> None:
    st.header("Activity")
    st.caption(worker_status())
    if st.button("Ping laptop"):
        queue(TaskType.PING)
    st.subheader("Tasks")
    tasks = store().list_tasks(50)
    if tasks:
        st.dataframe(
            pd.DataFrame(tasks)[["created_at", "type", "state", "requested_by", "error", "result"]],
            hide_index=True,
            use_container_width=True,
        )
    st.subheader("Log")
    kind = st.selectbox("Show", ["all", "stuck", "security", "error", "info"])
    events = store().list_events(None if kind == "all" else kind)
    if events:
        st.dataframe(
            pd.DataFrame(events)[["created_at", "kind", "agent", "message", "url"]],
            hide_index=True,
            use_container_width=True,
        )
    else:
        st.caption("Nothing logged yet.")


# --------------------------------------------------------------------------- main
require_login()
_start = os.environ.get("DASHBOARD_START_PAGE", "jobs")  # used by tests to open a given page
nav = st.navigation(
    [
        st.Page(page_jobs, title="Jobs", icon="📋", url_path="jobs", default=_start == "jobs"),
        st.Page(page_profile, title="Profile", icon="👤", url_path="profile", default=_start == "profile"),
        st.Page(
            page_companies, title="Companies", icon="🏢", url_path="companies", default=_start == "companies"
        ),
        st.Page(
            page_activity, title="Activity", icon="📈", url_path="activity", default=_start == "activity"
        ),
    ]
)
with st.sidebar:
    if _secret("auth", "client_id") is not None and st.user.is_logged_in:
        st.caption(st.user.email)
        st.button("Sign out", on_click=st.logout)
nav.run()
