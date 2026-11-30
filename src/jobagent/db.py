"""Data access: the only module that talks to Supabase.

Agents, the coordinator and the dashboard all go through a `Store`. There
are two implementations with the same methods:

    SupabaseStore  the real one (Postgres tables + Storage bucket)
    MemoryStore    an in-memory copy used by tests and by `--offline` runs

Get the right one with `get_store()`.
"""

from __future__ import annotations

import mimetypes
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, Protocol

from jobagent.config import STORAGE_BUCKET, get_settings
from jobagent.models import Event, Job, Task, TaskState, TaskType


def _now() -> str:
    return datetime.now(UTC).isoformat()


def _clean(d: dict[str, Any]) -> dict[str, Any]:
    """Make a pydantic dump JSON-safe for the Supabase client."""
    out = {}
    for k, v in d.items():
        if isinstance(v, datetime):
            v = v.isoformat()
        elif hasattr(v, "value"):  # Enum
            v = v.value
        out[k] = v
    return out


class Store(Protocol):
    # profile
    def get_profile(self) -> dict[str, Any] | None: ...
    def save_profile(self, data: dict[str, Any], resume: dict[str, Any]) -> None: ...
    def get_company_tiers(self) -> list[dict[str, Any]]: ...
    def save_company_tiers(self, rows: list[dict[str, Any]]) -> None: ...
    # jobs
    def list_jobs(self) -> list[dict[str, Any]]: ...
    def get_job(self, job_id: str) -> dict[str, Any] | None: ...
    def upsert_job(self, job: Job) -> dict[str, Any]: ...
    def update_job(self, job_id: str, fields: dict[str, Any]) -> None: ...
    def find_job(self, dedupe_key: str) -> dict[str, Any] | None: ...
    def list_jobs_since(self, since_iso: str) -> list[dict[str, Any]]: ...
    # tasks
    def enqueue(self, task: Task) -> dict[str, Any]: ...
    def claim_next_task(self, worker: str, types: list[str] | None = None) -> dict[str, Any] | None: ...
    def finish_task(
        self, task_id: str, state: TaskState, result: dict | None = None, error: str | None = None
    ) -> None: ...
    def requeue_task(self, task_id: str, error: str) -> None: ...
    def list_tasks(self, limit: int = 100) -> list[dict[str, Any]]: ...
    def get_task(self, task_id: str) -> dict[str, Any] | None: ...
    def count_queued_tasks(self, types: list[str]) -> int: ...
    def tasks_since(self, type: str, since_iso: str) -> list[dict[str, Any]]: ...
    # postings the Scout has already handed on
    def recent_seen_urls(self, days: int = 30) -> set[str]: ...
    def mark_seen(self, urls: list[str], source: str) -> None: ...
    # events
    def log_event(self, event: Event) -> None: ...
    def list_events(self, kind: str | None = None, limit: int = 200) -> list[dict[str, Any]]: ...
    # workers
    def heartbeat(self, worker: str, version: str) -> None: ...
    def list_workers(self) -> list[dict[str, Any]]: ...
    # files
    def upload_file(self, local: Path, remote_path: str) -> str: ...
    def download_file(self, remote_path: str) -> bytes: ...
    def list_files(self, folder: str) -> list[str]: ...


# =========================================================================== #
class SupabaseStore:
    def __init__(self, url: str, key: str):
        from supabase import create_client

        self.client = create_client(url, key)

    # profile -------------------------------------------------------------- #
    def get_profile(self):
        rows = self.client.table("profile").select("*").eq("id", 1).execute().data
        return rows[0] if rows else None

    def save_profile(self, data, resume):
        self.client.table("profile").upsert({"id": 1, "data": data, "resume": resume}).execute()

    def get_company_tiers(self):
        return self.client.table("company_tiers").select("*").order("tier").order("name").execute().data

    def save_company_tiers(self, rows):
        names = [r["name"] for r in rows]
        existing = [r["name"] for r in self.client.table("company_tiers").select("name").execute().data]
        gone = [n for n in existing if n not in names]
        if gone:
            self.client.table("company_tiers").delete().in_("name", gone).execute()
        if rows:
            self.client.table("company_tiers").upsert(rows).execute()

    # jobs ----------------------------------------------------------------- #
    def list_jobs(self):
        return (
            self.client.table("jobs").select("*").order("score", desc=True, nullsfirst=False).execute().data
        )

    def get_job(self, job_id):
        rows = self.client.table("jobs").select("*").eq("id", job_id).execute().data
        return rows[0] if rows else None

    def upsert_job(self, job):
        row = _clean(job.model_dump(exclude_none=True, exclude={"id"}))
        return self.client.table("jobs").upsert(row, on_conflict="dedupe_key").execute().data[0]

    def update_job(self, job_id, fields):
        self.client.table("jobs").update(_clean(fields)).eq("id", job_id).execute()

    def find_job(self, dedupe_key):
        rows = self.client.table("jobs").select("*").eq("dedupe_key", dedupe_key).execute().data
        return rows[0] if rows else None

    def list_jobs_since(self, since_iso):
        return (
            self.client.table("jobs")
            .select("*")
            .gte("created_at", since_iso)
            .order("score", desc=True, nullsfirst=False)
            .execute()
            .data
        )

    # tasks ---------------------------------------------------------------- #
    def enqueue(self, task):
        row = _clean(task.model_dump(exclude_none=True, exclude={"id", "created_at", "attempts"}))
        return self.client.table("tasks").insert(row).execute().data[0]

    def claim_next_task(self, worker, types=None):
        rows = self.client.rpc("claim_next_task", {"p_worker": worker, "p_types": types}).execute().data
        return rows[0] if rows else None

    def finish_task(self, task_id, state, result=None, error=None):
        self.client.table("tasks").update(
            {"state": state.value, "result": result or {}, "error": error, "finished_at": _now()}
        ).eq("id", task_id).execute()

    def requeue_task(self, task_id, error):
        self.client.table("tasks").update({"state": "queued", "error": error}).eq("id", task_id).execute()

    def list_tasks(self, limit=100):
        return (
            self.client.table("tasks").select("*").order("created_at", desc=True).limit(limit).execute().data
        )

    def get_task(self, task_id):
        rows = self.client.table("tasks").select("*").eq("id", task_id).execute().data
        return rows[0] if rows else None

    def count_queued_tasks(self, types):
        res = (
            self.client.table("tasks")
            .select("id", count="exact")
            .eq("state", "queued")
            .in_("type", types)
            .execute()
        )
        return res.count or 0

    def tasks_since(self, type, since_iso):
        return (
            self.client.table("tasks")
            .select("*")
            .eq("type", type)
            .gte("created_at", since_iso)
            .order("created_at")
            .execute()
            .data
        )

    # seen postings --------------------------------------------------------- #
    def recent_seen_urls(self, days=30):
        since = (datetime.now(UTC) - timedelta(days=days)).isoformat()
        urls: set[str] = set()
        page = 1000  # PostgREST returns at most 1000 rows per request
        for start in range(0, 100_000, page):
            rows = (
                self.client.table("seen_postings")
                .select("url")
                .gte("first_seen", since)
                .range(start, start + page - 1)
                .execute()
                .data
            )
            urls |= {r["url"] for r in rows}
            if len(rows) < page:
                break
        return urls

    def mark_seen(self, urls, source):
        rows = [{"url": u, "source": source} for u in dict.fromkeys(urls) if u]
        for i in range(0, len(rows), 200):
            self.client.table("seen_postings").upsert(
                rows[i : i + 200], on_conflict="url", ignore_duplicates=True
            ).execute()

    # events --------------------------------------------------------------- #
    def log_event(self, event):
        self.client.table("events").insert(_clean(event.model_dump(exclude_none=True))).execute()

    def list_events(self, kind=None, limit=200):
        q = self.client.table("events").select("*").order("created_at", desc=True).limit(limit)
        if kind:
            q = q.eq("kind", kind)
        return q.execute().data

    # workers -------------------------------------------------------------- #
    def heartbeat(self, worker, version):
        self.client.table("workers").upsert(
            {"name": worker, "last_seen": _now(), "version": version}
        ).execute()

    def list_workers(self):
        return self.client.table("workers").select("*").execute().data

    # files ---------------------------------------------------------------- #
    def upload_file(self, local, remote_path):
        ctype = mimetypes.guess_type(str(local))[0] or "application/octet-stream"
        self.client.storage.from_(STORAGE_BUCKET).upload(
            remote_path, Path(local).read_bytes(), {"content-type": ctype, "upsert": "true"}
        )
        return remote_path

    def download_file(self, remote_path):
        return self.client.storage.from_(STORAGE_BUCKET).download(remote_path)

    def list_files(self, folder):
        items = self.client.storage.from_(STORAGE_BUCKET).list(folder)
        return [i["name"] for i in items]


# =========================================================================== #
class MemoryStore:
    """Same behaviour as SupabaseStore, kept in dictionaries. For tests and offline runs."""

    def __init__(self):
        self.profile: dict | None = None
        self.tiers: dict[str, dict] = {}
        self.jobs: dict[str, dict] = {}
        self.tasks: dict[str, dict] = {}
        self.events: list[dict] = []
        self.workers: dict[str, dict] = {}
        self.files: dict[str, bytes] = {}
        self.seen: dict[str, dict] = {}

    def get_profile(self):
        return self.profile

    def save_profile(self, data, resume):
        self.profile = {"id": 1, "data": data, "resume": resume, "updated_at": _now()}

    def get_company_tiers(self):
        return sorted(self.tiers.values(), key=lambda r: (r["tier"], r["name"]))

    def save_company_tiers(self, rows):
        self.tiers = {r["name"]: dict(r) for r in rows}

    def list_jobs(self):
        return sorted(self.jobs.values(), key=lambda j: -(j.get("score") or -1))

    def get_job(self, job_id):
        return self.jobs.get(job_id)

    def upsert_job(self, job):
        row = _clean(job.model_dump(exclude={"id"}))
        for existing in self.jobs.values():
            if existing["dedupe_key"] == row["dedupe_key"]:
                existing.update({k: v for k, v in row.items() if v is not None})
                return existing
        row["id"] = str(uuid.uuid4())
        row["created_at"] = _now()
        self.jobs[row["id"]] = row
        return row

    def update_job(self, job_id, fields):
        self.jobs[job_id].update(_clean(fields))

    def find_job(self, dedupe_key):
        return next((j for j in self.jobs.values() if j["dedupe_key"] == dedupe_key), None)

    def list_jobs_since(self, since_iso):
        rows = [j for j in self.jobs.values() if j["created_at"] >= since_iso]
        return sorted(rows, key=lambda j: -(j.get("score") or -1))

    def enqueue(self, task):
        row = _clean(task.model_dump())
        row.update(id=str(uuid.uuid4()), created_at=_now(), state=TaskState.QUEUED.value, attempts=0)
        self.tasks[row["id"]] = row
        return row

    def claim_next_task(self, worker, types=None):
        queued = [
            t for t in self.tasks.values() if t["state"] == "queued" and (types is None or t["type"] in types)
        ]
        if not queued:
            return None
        t = min(queued, key=lambda r: r["created_at"])
        t.update(state="running", worker=worker, started_at=_now(), attempts=t["attempts"] + 1)
        return t

    def finish_task(self, task_id, state, result=None, error=None):
        self.tasks[task_id].update(state=state.value, result=result or {}, error=error, finished_at=_now())

    def requeue_task(self, task_id, error):
        self.tasks[task_id].update(state="queued", error=error)

    def list_tasks(self, limit=100):
        return sorted(self.tasks.values(), key=lambda t: t["created_at"], reverse=True)[:limit]

    def get_task(self, task_id):
        return self.tasks.get(task_id)

    def count_queued_tasks(self, types):
        return sum(t["state"] == "queued" and t["type"] in types for t in self.tasks.values())

    def tasks_since(self, type, since_iso):
        rows = [t for t in self.tasks.values() if t["type"] == type and t["created_at"] >= since_iso]
        return sorted(rows, key=lambda t: t["created_at"])

    def recent_seen_urls(self, days=30):
        since = (datetime.now(UTC) - timedelta(days=days)).isoformat()
        return {u for u, r in self.seen.items() if r["first_seen"] >= since}

    def mark_seen(self, urls, source):
        for u in urls:
            if u and u not in self.seen:
                self.seen[u] = {"url": u, "source": source, "first_seen": _now()}

    def log_event(self, event):
        row = _clean(event.model_dump())
        row["created_at"] = _now()
        self.events.append(row)

    def list_events(self, kind=None, limit=200):
        rows = [e for e in reversed(self.events) if kind is None or e["kind"] == kind]
        return rows[:limit]

    def heartbeat(self, worker, version):
        self.workers[worker] = {"name": worker, "last_seen": _now(), "version": version}

    def list_workers(self):
        return list(self.workers.values())

    def upload_file(self, local, remote_path):
        self.files[remote_path] = Path(local).read_bytes()
        return remote_path

    def download_file(self, remote_path):
        return self.files[remote_path]

    def list_files(self, folder):
        prefix = folder.rstrip("/") + "/"
        return [p[len(prefix) :] for p in self.files if p.startswith(prefix)]


_memory_singleton: MemoryStore | None = None


def get_store(offline: bool = False) -> Store:
    """SupabaseStore when .env has Supabase keys, else (or with offline=True) a MemoryStore."""
    global _memory_singleton
    s = get_settings()
    if not offline and s.supabase_ready:
        return SupabaseStore(s.supabase_url, s.supabase_key)  # type: ignore[arg-type]
    if _memory_singleton is None:
        _memory_singleton = MemoryStore()
    return _memory_singleton


def new_task(type: TaskType, requested_by: str, job_id: str | None = None, **payload: Any) -> Task:
    return Task(type=type, requested_by=requested_by, job_id=job_id, payload=payload)
