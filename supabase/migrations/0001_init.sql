-- Dashibom (다시 봄) database schema
-- Paste this whole file into Supabase -> SQL Editor -> Run.
--
-- Security model:
--   * Row Level Security (RLS) is ON for every table.
--   * The browser (publishable key + the user's login) may only READ its own rows.
--   * All writes go through the backend, which uses the secret key and always
--     filters by the logged-in user's id.

-- ---------- learner profile ----------
create table if not exists public.profiles (
  id uuid primary key references auth.users(id) on delete cascade,
  display_name text,
  completed_level int not null default 4 check (completed_level between 0 and 5),
  gap_months int,
  theta double precision,               -- ability estimate from the rust check
  consent_at timestamptz,               -- research / privacy consent
  capture_token_hash text unique,       -- for the Apple Watch shortcut
  savings_multiplier double precision not null default 2.5,
  created_at timestamptz not null default now()
);

-- ---------- rust check (adaptive test) ----------
create table if not exists public.rust_sessions (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references auth.users(id) on delete cascade,
  status text not null default 'active' check (status in ('active', 'finished')),
  current_item_id text,
  current_options jsonb,
  result jsonb,
  created_at timestamptz not null default now(),
  finished_at timestamptz
);

create table if not exists public.rust_responses (
  id bigint generated always as identity primary key,
  session_id uuid not null references public.rust_sessions(id) on delete cascade,
  user_id uuid not null references auth.users(id) on delete cascade,
  item_id text not null,
  correct boolean not null,
  answered_at timestamptz not null default now()
);

-- ---------- captured life moments ----------
create table if not exists public.moments (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references auth.users(id) on delete cascade,
  capture_channel text not null default 'phone'
    check (capture_channel in ('phone', 'watch', 'voice', 'listening')),
  text text not null,                    -- what was said (audio is never stored)
  relationship text not null default 'friend',
  lesson jsonb,                          -- generated Korean lesson + agent trace
  features jsonb,                        -- ranker features
  rank_score double precision,
  ranker text,
  status text not null default 'pending'
    check (status in ('pending', 'approved', 'rejected', 'failed')),
  created_at timestamptz not null default now(),
  decided_at timestamptz
);

-- ---------- flashcards ----------
create table if not exists public.cards (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references auth.users(id) on delete cascade,
  source text not null check (source in ('life', 'textbook', 'webtoon')),
  moment_id uuid references public.moments(id) on delete set null,
  item_id text,
  front text not null,                   -- Korean
  back text not null,                    -- meaning
  extra jsonb,                           -- romanization, parts, mnemonic, context
  prior_known boolean not null default false,
  stability double precision not null default 0,
  difficulty double precision not null default 0,
  reps int not null default 0,
  lapses int not null default 0,
  last_review_at timestamptz,
  due_at timestamptz not null default now(),
  created_at timestamptz not null default now(),
  unique (user_id, item_id)
);
create index if not exists cards_due_idx on public.cards (user_id, due_at);

-- ---------- reviews (the study data) ----------
create table if not exists public.reviews (
  id bigint generated always as identity primary key,
  user_id uuid not null references auth.users(id) on delete cascade,
  card_id uuid not null references public.cards(id) on delete cascade,
  grade int not null check (grade between 1 and 4),
  recalled boolean not null,
  channel text not null default 'app',
  source text not null,
  prior_known boolean not null,
  reps_before int not null,
  lapses_before int not null,
  elapsed_days double precision not null,
  r_fsrs double precision not null,       -- FSRS prediction made before answering
  reviewed_at timestamptz not null default now()
);
create index if not exists reviews_user_idx on public.reviews (user_id, reviewed_at);

-- ---------- notifications ----------
create table if not exists public.push_subscriptions (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references auth.users(id) on delete cascade,
  endpoint text not null unique,
  p256dh text not null,
  auth text not null,
  created_at timestamptz not null default now()
);

create table if not exists public.nudges (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references auth.users(id) on delete cascade,
  card_id uuid references public.cards(id) on delete set null,
  slot int not null,                     -- hour of day chosen by the bandit
  policy text not null default 'bandit',
  sent_at timestamptz not null default now(),
  opened_at timestamptz
);

-- ---------- Row Level Security ----------
alter table public.profiles enable row level security;
alter table public.rust_sessions enable row level security;
alter table public.rust_responses enable row level security;
alter table public.moments enable row level security;
alter table public.cards enable row level security;
alter table public.reviews enable row level security;
alter table public.push_subscriptions enable row level security;
alter table public.nudges enable row level security;

create policy "read own profile" on public.profiles for select to authenticated using (id = auth.uid());
create policy "read own rust sessions" on public.rust_sessions for select to authenticated using (user_id = auth.uid());
create policy "read own rust responses" on public.rust_responses for select to authenticated using (user_id = auth.uid());
create policy "read own moments" on public.moments for select to authenticated using (user_id = auth.uid());
create policy "read own cards" on public.cards for select to authenticated using (user_id = auth.uid());
create policy "read own reviews" on public.reviews for select to authenticated using (user_id = auth.uid());
create policy "read own nudges" on public.nudges for select to authenticated using (user_id = auth.uid());
-- push_subscriptions: no browser access at all (backend only).

-- "Automatically expose new tables" is off, so grant read access explicitly.
grant usage on schema public to authenticated, service_role;
grant select on public.profiles, public.rust_sessions, public.rust_responses,
  public.moments, public.cards, public.reviews, public.nudges to authenticated;
grant all on all tables in schema public to service_role;
grant usage, select on all sequences in schema public to service_role;
