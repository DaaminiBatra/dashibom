-- Dashibom: speaking practice attempts.
-- Paste into Supabase -> SQL Editor -> Run (after 0001_init.sql).

create table if not exists public.speech_attempts (
  id bigint generated always as identity primary key,
  user_id uuid not null references auth.users(id) on delete cascade,
  mode text not null check (mode in ('say', 'free')),   -- say it back / try it yourself
  input text not null default 'voice' check (input in ('voice', 'typed')),
  card_id uuid references public.cards(id) on delete set null,
  target text,            -- sentence to say back (say mode) or meaning (free mode)
  heard text not null,    -- what the speech recognizer heard / what was typed
  score int,
  result jsonb,
  created_at timestamptz not null default now()
);
create index if not exists speech_attempts_user_idx on public.speech_attempts (user_id, created_at);

alter table public.speech_attempts enable row level security;
create policy "read own speech attempts" on public.speech_attempts
  for select to authenticated using (user_id = auth.uid());
grant select on public.speech_attempts to authenticated;
grant all on public.speech_attempts to service_role;
grant usage, select on all sequences in schema public to service_role;
