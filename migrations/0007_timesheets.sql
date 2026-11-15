-- 0007_timesheets.sql
-- Phase 6: Sling-shaped timesheets for the labor side of the dashboard.

create table if not exists timesheets (
    id            uuid primary key default gen_random_uuid(),
    employee_id   uuid not null references employees(id) on delete cascade,
    clock_in      timestamptz not null,
    clock_out     timestamptz,
    break_minutes int not null default 0,
    source        text not null default 'manual' check (source in ('sling_csv', 'manual')),
    created_at    timestamptz not null default now(),
    updated_at    timestamptz not null default now()
);
drop trigger if exists timesheets_set_updated_at on timesheets;
create trigger timesheets_set_updated_at before update on timesheets
    for each row execute function set_updated_at();
create index if not exists idx_timesheets_emp on timesheets(employee_id, clock_in);
