-- Job Agent: initial schema (phase 1).
-- Safe to run more than once. Run in Supabase: Dashboard > SQL Editor > New query > paste this file > Run.
-- Later phases add files 0002_..., 0003_... ; run each new one once, in order.
--
-- Security model: Row Level Security is ON for every table with NO policies,
-- so the public "anon" key can read nothing. Only the secret (service_role)
-- key, which lives in your .env and in the dashboard's private secrets, can
-- read or write. The dashboard itself is protected by Google sign-in.

create extension if not exists pgcrypto;

-- ---------------------------------------------------------------- helpers
create or replace function set_updated_at() returns trigger
language plpgsql as $$
begin
  new.updated_at = now();
  return new;
end $$;

-- ---------------------------------------------------------------- profile
-- One row (id = 1): your profile (preferences, answer bank) and master resume, as JSON.
create table if not exists profile (
  id          int primary key default 1 check (id = 1),
  data        jsonb not null,
  resume      jsonb not null,
  updated_at  timestamptz not null default now()
);
create or replace trigger profile_updated before update on profile
  for each row execute function set_updated_at();

-- ---------------------------------------------------------------- company tiers
create table if not exists company_tiers (
  name     text primary key,
  tier     int  not null check (tier between 1 and 3),
  aliases  text[] not null default '{}'
);

-- ---------------------------------------------------------------- jobs
create table if not exists jobs (
  id                  uuid primary key default gen_random_uuid(),
  dedupe_key          text not null unique,
  source              text not null,
  source_url          text,
  company             text not null,
  title               text not null,
  location            text,
  remote              boolean,
  salary_text         text,
  posted_at           timestamptz,
  apply_method        text not null default 'unknown',
  apply_url           text,
  contact_email       text,
  poster_name         text,
  poster_profile_url  text,
  jd_text             text,
  summary             text,
  key_requirements    jsonb not null default '[]',
  score               int check (score between 0 and 100),
  score_reason        text,
  company_tier        int,
  status              text not null default 'New',
  resume_path         text,
  cover_letter_path   text,
  notes               text,
  created_at          timestamptz not null default now(),
  updated_at          timestamptz not null default now()
);
create index if not exists jobs_status_idx on jobs (status);
create index if not exists jobs_score_idx on jobs (score desc nulls last);
create or replace trigger jobs_updated before update on jobs
  for each row execute function set_updated_at();

-- ---------------------------------------------------------------- tasks (the queue)
create table if not exists tasks (
  id            uuid primary key default gen_random_uuid(),
  type          text not null,
  state         text not null default 'queued'
                check (state in ('queued', 'running', 'done', 'failed', 'needs_user')),
  job_id        uuid references jobs (id) on delete cascade,
  payload       jsonb not null default '{}',
  result        jsonb not null default '{}',
  error         text,
  attempts      int not null default 0,
  requested_by  text not null default 'system',
  worker        text,
  created_at    timestamptz not null default now(),
  started_at    timestamptz,
  finished_at   timestamptz
);
create index if not exists tasks_queue_idx on tasks (state, created_at);

-- Atomically hand the oldest queued task to one worker.
-- `skip locked` means two workers can never grab the same task.
create or replace function claim_next_task(p_worker text, p_types text[] default null)
returns setof tasks
language plpgsql as $$
begin
  return query
  update tasks t
     set state = 'running', worker = p_worker, started_at = now(), attempts = t.attempts + 1
   where t.id = (
     select id from tasks
      where state = 'queued'
        and (p_types is null or type = any (p_types))
      order by created_at
      limit 1
      for update skip locked
   )
  returning t.*;
end $$;

-- ---------------------------------------------------------------- events (logs)
-- kind: info | stuck | security | error. "stuck" rows are the improvement backlog.
create table if not exists events (
  id               bigint generated always as identity primary key,
  kind             text not null,
  agent            text not null,
  message          text not null,
  job_id           uuid references jobs (id) on delete set null,
  task_id          uuid references tasks (id) on delete set null,
  url              text,
  details          jsonb not null default '{}',
  screenshot_path  text,
  resolved         boolean not null default false,
  created_at       timestamptz not null default now()
);
create index if not exists events_kind_idx on events (kind, created_at desc);

-- ---------------------------------------------------------------- worker heartbeat
create table if not exists workers (
  name       text primary key,
  last_seen  timestamptz not null default now(),
  version    text
);

-- ---------------------------------------------------------------- lock everything down
alter table profile       enable row level security;
alter table company_tiers enable row level security;
alter table jobs          enable row level security;
alter table tasks         enable row level security;
alter table events        enable row level security;
alter table workers       enable row level security;

-- ---------------------------------------------------------------- file storage
-- Private bucket for resumes, cover letters and screenshots.
insert into storage.buckets (id, name, public)
values ('documents', 'documents', false)
on conflict (id) do nothing;
