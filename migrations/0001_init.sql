-- 0001_init.sql
-- Phase 0: core tables (location + employees) plus shared helpers.
-- Later phases add positions/qualifications, availability, schedules,
-- inventory and sales as their own numbered migrations.
--
-- This file is applied exactly once by migrations/apply.py, but it is written
-- to be safe to paste into the Supabase SQL editor more than once as well.

create extension if not exists pgcrypto;  -- provides gen_random_uuid()

-- Shared trigger function: keep updated_at current on every UPDATE.
create or replace function set_updated_at()
returns trigger as $$
begin
    new.updated_at = now();
    return new;
end;
$$ language plpgsql;

-- ---------------------------------------------------------------------------
-- locations
-- Single location for now, but core tables carry location_id so a second
-- location does not require a rewrite.
-- ---------------------------------------------------------------------------
create table if not exists locations (
    id          uuid primary key default gen_random_uuid(),
    name        text not null unique,
    timezone    text not null default 'America/New_York',
    created_at  timestamptz not null default now(),
    updated_at  timestamptz not null default now()
);

drop trigger if exists locations_set_updated_at on locations;
create trigger locations_set_updated_at
    before update on locations
    for each row execute function set_updated_at();

-- ---------------------------------------------------------------------------
-- employees
-- ---------------------------------------------------------------------------
create table if not exists employees (
    id                  uuid primary key default gen_random_uuid(),
    location_id         uuid references locations(id) on delete set null,
    name                text not null,
    email               text unique,
    phone               text,
    auth_user_id        uuid,                       -- links to Supabase Auth (Phase 1)
    role                text not null default 'staff' check (role in ('owner', 'staff')),
    hourly_rate         numeric(8,2) not null default 0,
    max_hours_per_week  integer not null default 40,
    min_hours_per_week  integer,                    -- nullable
    active              boolean not null default true,
    created_at          timestamptz not null default now(),
    updated_at          timestamptz not null default now()
);

drop trigger if exists employees_set_updated_at on employees;
create trigger employees_set_updated_at
    before update on employees
    for each row execute function set_updated_at();

create index if not exists idx_employees_location on employees(location_id);
create index if not exists idx_employees_active on employees(active);
