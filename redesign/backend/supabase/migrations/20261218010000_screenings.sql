-- screenings: every assessment a mother runs, saved automatically for her history.
-- Run once in the Supabase SQL editor, after 20261218000000_init.sql.

create table public.screenings (
  id bigint generated always as identity primary key,
  mother_id uuid not null references public.profiles (id) on delete cascade,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  transcript text not null default '',
  symptoms jsonb not null default '[]',
  risk_level text not null check (risk_level in ('HIGH', 'MODERATE', 'LOW', 'UNKNOWN')),
  reasons jsonb not null default '[]',
  recommendation text not null default '',
  advice jsonb not null default '[]',
  extraction_method text,
  gestational_weeks integer check (gestational_weeks between 1 and 45),
  village text not null default ''
);

create index screenings_mother_id_created_at_idx on public.screenings (mother_id, created_at desc);

revoke all on public.screenings from anon, authenticated;
grant select, insert on public.screenings to authenticated;
-- re-running the assessment on the same screening updates its row
grant update (
  transcript, symptoms, risk_level, reasons, recommendation, advice,
  extraction_method, gestational_weeks, village, updated_at
) on public.screenings to authenticated;

alter table public.screenings enable row level security;

-- Only the mother herself; health workers see cases she chooses to send, not her history.
create policy "mother reads own screenings" on public.screenings
  for select to authenticated
  using (mother_id = (select auth.uid()));

create policy "mother adds own screenings" on public.screenings
  for insert to authenticated
  with check (mother_id = (select auth.uid()));

create policy "mother updates own screenings" on public.screenings
  for update to authenticated
  using (mother_id = (select auth.uid()))
  with check (mother_id = (select auth.uid()));
