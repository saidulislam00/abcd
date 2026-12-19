-- Saves the mother's location (phone GPS or a point she tapped on the map) with her case,
-- so the health worker can open it on a map. Run once in the Supabase SQL editor.
--
-- Read access follows the existing care_cases policies: the mother herself and approved
-- health workers. Workers cannot change it: their update grant covers only the BP,
-- doctor and follow-up columns.

alter table public.care_cases
  add column latitude double precision check (latitude between -90 and 90),
  add column longitude double precision check (longitude between -180 and 180),
  add column location_source text check (location_source in ('gps', 'map')),
  add constraint care_cases_location_complete check (
    (latitude is null and longitude is null and location_source is null)
    or (latitude is not null and longitude is not null and location_source is not null)
  );
