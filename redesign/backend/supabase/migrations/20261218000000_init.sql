-- Matrikontho: accounts, mother cases and assessments, with Row Level Security.
-- Run once on a new Supabase project (SQL editor, or `supabase db push`).
--
-- Accounts and profiles are created only by the backend with the service-role
-- key (app/accounts.py). Users can never insert or edit their own profile, so
-- they cannot give themselves a role or approve themselves.

-- profiles -----------------------------------------------------------------------

create table public.profiles (
  id uuid primary key references auth.users (id) on delete cascade,
  role text not null check (role in ('mother', 'health_worker')),
  login_id text not null,                   -- phone for mothers, username for health workers
  full_name text not null,
  phone text not null default '',
  designation text not null default '',
  health_complex text not null default '',
  assigned_area text not null default '',
  approved boolean not null default false,  -- health workers can log in once an admin sets this
  is_demo boolean not null default false,
  created_at timestamptz not null default now(),
  unique (role, login_id)
);

-- care_cases: a mother's case, routed to a health worker (used from Sprint 3) -----

create table public.care_cases (
  id bigint generated always as identity primary key,
  mother_id uuid references public.profiles (id) on delete set null,
  mother_name text not null,
  mother_phone text not null default '',
  pregnancy_week text not null default '',
  location text not null default '',
  risk_level text not null check (risk_level in ('High Risk', 'Moderate Risk', 'Low Risk')),
  symptoms jsonb not null default '[]',
  transcript text not null default '',
  hospital_id text not null default '',
  hospital_name text not null default '',
  ambulance_phone text not null default '',
  assigned_worker_id uuid references public.profiles (id) on delete set null,
  assigned_worker_name text not null default '',
  routing_note text not null default '',
  bp_systolic integer check (bp_systolic between 40 and 300),
  bp_diastolic integer check (bp_diastolic between 20 and 200),
  bp_notes text not null default '',
  bp_recorded_at timestamptz,
  sent_to_doctor boolean not null default false,
  doctor_name text not null default '',
  sent_to_doctor_at timestamptz,
  worker_action_note text not null default '',
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

create index care_cases_mother_id_idx on public.care_cases (mother_id);
create index care_cases_assigned_worker_id_idx on public.care_cases (assigned_worker_id);

-- assessments: the anonymised screening log behind the dashboard (Sprint 3) --------

create table public.assessments (
  id bigint generated always as identity primary key,
  created_by uuid references public.profiles (id) on delete set null,
  created_at timestamptz not null default now(),
  patient_name text,
  pregnancy_status text,
  gestational_weeks integer check (gestational_weeks > 0),
  transcript text not null default '',
  extraction_method text,
  extraction_json jsonb not null default '{}',
  risk_level text,
  reasons jsonb not null default '[]',
  recommendation text,
  advice text,
  referral_sms text,
  speaker text,
  village text,
  bp_systolic integer check (bp_systolic > 0),
  bp_diastolic integer check (bp_diastolic > 0),
  referral_facility text,
  sms_sent boolean not null default false
);

create index assessments_created_by_idx on public.assessments (created_by);

-- helper ---------------------------------------------------------------------------

-- security definer so policies can check the caller's profile without recursion.
create function public.is_approved_worker()
returns boolean
language sql
stable
security definer
set search_path = ''
as $$
  select exists (
    select 1 from public.profiles
    where id = (select auth.uid()) and role = 'health_worker' and approved
  );
$$;

revoke execute on function public.is_approved_worker() from public, anon;
grant execute on function public.is_approved_worker() to authenticated;

-- grants: anon gets nothing; authenticated gets only what the app does ---------------

revoke all on public.profiles, public.care_cases, public.assessments from anon, authenticated;

grant select on public.profiles to authenticated;
grant select, insert on public.care_cases to authenticated;
-- health workers may change only their own fields on a case
grant update (
  bp_systolic, bp_diastolic, bp_notes, bp_recorded_at,
  sent_to_doctor, doctor_name, sent_to_doctor_at,
  worker_action_note, updated_at
) on public.care_cases to authenticated;
grant select, insert on public.assessments to authenticated;

-- Row Level Security -------------------------------------------------------------------

alter table public.profiles enable row level security;
alter table public.care_cases enable row level security;
alter table public.assessments enable row level security;

create policy "read own profile" on public.profiles
  for select to authenticated
  using (id = (select auth.uid()));

create policy "mother reads own cases" on public.care_cases
  for select to authenticated
  using (
    mother_id = (select auth.uid())
    or (
      mother_phone <> ''
      and mother_phone = (
        select p.phone from public.profiles p
        where p.id = (select auth.uid()) and p.role = 'mother'
      )
    )
  );

create policy "mother creates own cases" on public.care_cases
  for insert to authenticated
  with check (mother_id = (select auth.uid()));

-- The backend narrows the list to the worker's hospital or area; the database
-- only requires that the worker is approved.
create policy "approved worker reads cases" on public.care_cases
  for select to authenticated
  using ((select public.is_approved_worker()));

create policy "approved worker updates cases" on public.care_cases
  for update to authenticated
  using ((select public.is_approved_worker()))
  with check ((select public.is_approved_worker()));

create policy "insert own assessments" on public.assessments
  for insert to authenticated
  with check (created_by = (select auth.uid()));

create policy "read own assessments" on public.assessments
  for select to authenticated
  using (created_by = (select auth.uid()));

create policy "approved worker reads assessments" on public.assessments
  for select to authenticated
  using ((select public.is_approved_worker()));
