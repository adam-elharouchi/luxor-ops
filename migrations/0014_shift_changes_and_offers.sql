-- Why a published shift changed, and who changed it.
create table if not exists shift_changes (
    id            uuid primary key default gen_random_uuid(),
    schedule_id   uuid not null references schedules(id) on delete cascade,
    employee_id   uuid references employees(id) on delete set null,   -- whose shift
    changed_by    uuid references employees(id) on delete set null,
    action        text not null check (action in ('added', 'removed', 'reassigned')),
    shift_summary text not null,                                       -- "Thu Nov 27, 9:00–15:00 · Barista"
    reason        text not null,
    created_at    timestamptz not null default now()
);
create index if not exists idx_shift_changes_schedule on shift_changes(schedule_id, created_at);
create index if not exists idx_shift_changes_employee on shift_changes(employee_id, created_at);

-- Someone can't work a shift and offers it to everyone, or to one coworker.
-- Someone takes it, then the owner or a manager approves before it changes.
create table if not exists shift_offers (
    id          uuid primary key default gen_random_uuid(),
    shift_id    uuid not null references shifts(id) on delete cascade,
    offered_by  uuid not null references employees(id) on delete cascade,
    offered_to  uuid references employees(id) on delete cascade,      -- null = anyone who can work it
    taken_by    uuid references employees(id) on delete set null,
    note        text,
    status      text not null default 'open'
                check (status in ('open', 'taken', 'approved', 'declined', 'cancelled')),
    decided_by  uuid references employees(id) on delete set null,
    decided_at  timestamptz,
    created_at  timestamptz not null default now()
);
create index if not exists idx_shift_offers_status on shift_offers(status, created_at);
create unique index if not exists one_live_offer_per_shift
    on shift_offers(shift_id) where status in ('open', 'taken');
