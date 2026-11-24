-- Lock the Supabase public API out of every table.
--
-- Luxor Ops talks to Postgres directly as the `postgres` role (DATABASE_URL),
-- which bypasses row level security. Nothing uses Supabase's REST/GraphQL API
-- or its anon / authenticated keys, so those roles get no access at all:
--   * RLS on for every table, with no policies  -> the API roles see zero rows
--   * table, sequence and function grants revoked from anon and authenticated
--   * the same for any table created later
-- Safe to run more than once. Paste into the Supabase SQL editor, or let
-- migrations/apply.py run it on deploy.

do $$
declare t record;
begin
  for t in select tablename from pg_tables where schemaname = 'public' loop
    execute format('alter table public.%I enable row level security', t.tablename);
  end loop;
end $$;

revoke all on all tables    in schema public from anon, authenticated;
revoke all on all sequences in schema public from anon, authenticated;
revoke all on all functions in schema public from anon, authenticated;

alter default privileges in schema public revoke all on tables    from anon, authenticated;
alter default privileges in schema public revoke all on sequences from anon, authenticated;
alter default privileges in schema public revoke all on functions from anon, authenticated;

-- Supabase's advisor flags trigger functions without a fixed search_path.
alter function public.set_updated_at() set search_path = public, pg_temp;
