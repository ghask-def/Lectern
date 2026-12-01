-- Run once in the Supabase SQL editor (or with the Supabase CLI) before starting the backend.

create table if not exists public.lectures (
  id uuid primary key,
  user_id uuid not null references auth.users (id) on delete cascade,
  topic text not null,
  title text not null,
  total_minutes integer not null,
  module_count integer not null,
  modules_ready integer not null default 0,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  data jsonb not null
);

create index if not exists lectures_user_created_idx on public.lectures (user_id, created_at desc);

-- The backend writes with the service role key, which bypasses these policies. They keep the
-- table private if it's ever read with a user's own token.
alter table public.lectures enable row level security;

drop policy if exists "Users can read their own lectures" on public.lectures;
create policy "Users can read their own lectures"
  on public.lectures for select
  to authenticated
  using ((select auth.uid()) = user_id);
