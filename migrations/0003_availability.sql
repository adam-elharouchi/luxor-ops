-- 0003_availability.sql
-- Phase 2: operating hours, shift rules, coverage requirements, app settings,
-- availability (sets + blocks), and time-off.
-- day_of_week is 0=Monday .. 6=Sunday (matches Python date.weekday()).

-- ---------------------------------------------------------------------------
-- operating_hours: one row per day; null open/close = closed that day
-- ---------------------------------------------------------------------------
create table if not exists operating_hours (
    id          uuid primary key default gen_random_uuid(),
    location_id uuid references locations(id) on delete cascade,
    day_of_week int not null check (day_of_week between 0 and 6),
    open_time   time,
    close_time  time,
    created_at  timestamptz not null default now(),
    updated_at  timestamptz not null default now(),
    unique (location_id, day_of_week)
);
drop trigger if exists operating_hours_set_updated_at on operating_hours;
create trigger operating_hours_set_updated_at before update on operating_hours
    for each row execute function set_updated_at();

-- ---------------------------------------------------------------------------
-- shift_rules: single-row config per location
-- ---------------------------------------------------------------------------
create table if not exists shift_rules (
    id                            uuid primary key default gen_random_uuid(),
    location_id                   uuid unique references locations(id) on delete cascade,
    min_shift_hours               numeric(4,2) not null default 3,
    max_shift_hours               numeric(4,2) not null default 8,
    slot_minutes                  int not null default 30,
    max_days_per_week             int not null default 5,
    min_rest_hours_between_shifts numeric(4,2) not null default 10,
    created_at                    timestamptz not null default now(),
    updated_at                    timestamptz not null default now()
);
drop trigger if exists shift_rules_set_updated_at on shift_rules;
create trigger shift_rules_set_updated_at before update on shift_rules
    for each row execute function set_updated_at();

-- ---------------------------------------------------------------------------
-- coverage_requirements: desired staffing per day/time-band/position
-- ---------------------------------------------------------------------------
create table if not exists coverage_requirements (
    id          uuid primary key default gen_random_uuid(),
    location_id uuid references locations(id) on delete cascade,
    day_of_week int not null check (day_of_week between 0 and 6),
    start_time  time not null,
    end_time    time not null,
    position_id uuid references positions(id) on delete cascade,
    min_staff   int not null default 1,
    ideal_staff int not null default 1,
    created_at  timestamptz not null default now(),
    updated_at  timestamptz not null default now()
);
drop trigger if exists coverage_requirements_set_updated_at on coverage_requirements;
create trigger coverage_requirements_set_updated_at before update on coverage_requirements
    for each row execute function set_updated_at();
create index if not exists idx_coverage_day on coverage_requirements(location_id, day_of_week);

-- ---------------------------------------------------------------------------
-- app_settings: single-row config per location (semester + submission deadline)
-- ---------------------------------------------------------------------------
create table if not exists app_settings (
    id                       uuid primary key default gen_random_uuid(),
    location_id              uuid unique references locations(id) on delete cascade,
    semester_start           date,
    semester_end             date,
    submission_deadline_dow  int check (submission_deadline_dow between 0 and 6),
    submission_deadline_time time,
    created_at               timestamptz not null default now(),
    updated_at               timestamptz not null default now()
);
drop trigger if exists app_settings_set_updated_at on app_settings;
create trigger app_settings_set_updated_at before update on app_settings
    for each row execute function set_updated_at();

-- ---------------------------------------------------------------------------
-- availability_sets + availability_blocks
-- ---------------------------------------------------------------------------
create table if not exists availability_sets (
    id             uuid primary key default gen_random_uuid(),
    employee_id    uuid not null references employees(id) on delete cascade,
    period_type    text not null check (period_type in ('weekly', 'monthly', 'semester')),
    effective_from date not null,
    effective_to   date not null,
    note           text,
    status         text not null default 'active' check (status in ('active', 'superseded')),
    created_at     timestamptz not null default now(),
    updated_at     timestamptz not null default now()
);
drop trigger if exists availability_sets_set_updated_at on availability_sets;
create trigger availability_sets_set_updated_at before update on availability_sets
    for each row execute function set_updated_at();
create index if not exists idx_avail_sets_emp on availability_sets(employee_id, status);

create table if not exists availability_blocks (
    id                  uuid primary key default gen_random_uuid(),
    availability_set_id uuid not null references availability_sets(id) on delete cascade,
    day_of_week         int not null check (day_of_week between 0 and 6),
    start_time          time not null,
    end_time            time not null,
    preference          text not null default 'available' check (preference in ('available', 'preferred')),
    created_at          timestamptz not null default now()
);
create index if not exists idx_avail_blocks_set on availability_blocks(availability_set_id);

-- ---------------------------------------------------------------------------
-- time_off
-- ---------------------------------------------------------------------------
create table if not exists time_off (
    id             uuid primary key default gen_random_uuid(),
    employee_id    uuid not null references employees(id) on delete cascade,
    start_datetime timestamptz not null,
    end_datetime   timestamptz not null,
    reason         text,
    status         text not null default 'requested' check (status in ('requested', 'approved', 'denied')),
    created_at     timestamptz not null default now(),
    updated_at     timestamptz not null default now()
);
drop trigger if exists time_off_set_updated_at on time_off;
create trigger time_off_set_updated_at before update on time_off
    for each row execute function set_updated_at();
create index if not exists idx_time_off_emp on time_off(employee_id, status);
