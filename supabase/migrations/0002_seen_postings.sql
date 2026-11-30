-- Job Agent: phase 2. Run once in Supabase: SQL Editor > New query > paste > Run. Safe to re-run.
--
-- Every posting the Scout hands to the Parser is remembered here by URL, so later
-- scans skip it even when the Parser dropped it (not a PM role, too old, excluded).
-- That saves LinkedIn page views and Gemini calls.

create table if not exists seen_postings (
  url         text primary key,
  source      text not null,
  first_seen  timestamptz not null default now()
);
create index if not exists seen_postings_first_seen_idx on seen_postings (first_seen desc);
alter table seen_postings enable row level security;

-- The digest and the 8 AM schedule look up tasks by type and time.
create index if not exists tasks_type_created_idx on tasks (type, created_at desc);
