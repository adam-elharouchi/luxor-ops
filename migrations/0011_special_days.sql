-- Holidays and one-off hours. A row overrides the weekly hours for that date;
-- no open/close time means the cafe is closed that day.
create table if not exists special_days (
    id          uuid primary key default gen_random_uuid(),
    location_id uuid not null references locations(id) on delete cascade,
    day         date not null,
    open_time   time,
    close_time  time,
    note        text,
    created_at  timestamptz not null default now(),
    unique (location_id, day),
    constraint special_days_hours check (
        (open_time is null and close_time is null) or
        (open_time is not null and close_time is not null and close_time > open_time))
);
