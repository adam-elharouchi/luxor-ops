-- 0004_schedules.sql
-- Phase 3: schedules + shifts.

create table if not exists schedules (
    id               uuid primary key default gen_random_uuid(),
    location_id      uuid references locations(id) on delete cascade,
    week_start       date not null,                 -- Monday
    status           text not null default 'draft' check (status in ('draft', 'published')),
    generated_at     timestamptz,
    solver_status    text,
    fairness_summary jsonb,
    ai_explanation   text,
    created_at       timestamptz not null default now(),
    updated_at       timestamptz not null default now(),
    unique (location_id, week_start)
);
drop trigger if exists schedules_set_updated_at on schedules;
create trigger schedules_set_updated_at before update on schedules
    for each row execute function set_updated_at();

create table if not exists shifts (
    id             uuid primary key default gen_random_uuid(),
    schedule_id    uuid not null references schedules(id) on delete cascade,
    employee_id    uuid not null references employees(id) on delete cascade,
    position_id    uuid references positions(id) on delete set null,
    start_datetime timestamptz not null,
    end_datetime   timestamptz not null,
    is_opener      boolean not null default false,
    is_closer      boolean not null default false,
    locked         boolean not null default false,
    source         text not null default 'generated' check (source in ('generated', 'manual')),
    created_at     timestamptz not null default now(),
    updated_at     timestamptz not null default now()
);
drop trigger if exists shifts_set_updated_at on shifts;
create trigger shifts_set_updated_at before update on shifts
    for each row execute function set_updated_at();
create index if not exists idx_shifts_schedule on shifts(schedule_id);
create index if not exists idx_shifts_employee on shifts(employee_id);
