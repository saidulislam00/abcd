-- Adds the admin role: an admin approves health workers from the app.
-- Run once in the Supabase SQL editor, after the earlier migrations.
--
-- Admin accounts are created only with the service-role key (never by sign-up),
-- and the API does the approving after checking the caller is an admin.
-- An admin gets no extra database rights here; RLS still shows them only their own profile.

alter table public.profiles drop constraint profiles_role_check;
alter table public.profiles
  add constraint profiles_role_check check (role in ('mother', 'health_worker', 'admin'));
