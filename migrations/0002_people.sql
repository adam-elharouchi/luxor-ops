-- 0002_people.sql
-- Phase 1: positions, position assignments, and per-employee qualifications.

-- ---------------------------------------------------------------------------
-- positions (e.g. Barista, Cashier)
-- ---------------------------------------------------------------------------
create table if not exists positions (
    id          uuid primary key default gen_random_uuid(),
    location_id uuid references locations(id) on delete set null,
    name        text not null,
    created_at  timestamptz not null default now(),
    updated_at  timestamptz not null default now(),
    unique (location_id, name)
);

drop trigger if exists positions_set_updated_at on positions;
create trigger positions_set_updated_at
    before update on positions
    for each row execute function set_updated_at();

-- ---------------------------------------------------------------------------
-- employee_positions: which positions an employee can work (many-to-many)
-- ---------------------------------------------------------------------------
create table if not exists employee_positions (
    employee_id uuid not null references employees(id) on delete cascade,
    position_id uuid not null references positions(id) on delete cascade,
    primary key (employee_id, position_id)
);

-- ---------------------------------------------------------------------------
-- qualifications: one row per employee (keys / closing procedures)
-- ---------------------------------------------------------------------------
create table if not exists qualifications (
    employee_id uuid primary key references employees(id) on delete cascade,
    can_open    boolean not null default false,
    can_close   boolean not null default false,
    updated_at  timestamptz not null default now()
);

drop trigger if exists qualifications_set_updated_at on qualifications;
create trigger qualifications_set_updated_at
    before update on qualifications
    for each row execute function set_updated_at();
