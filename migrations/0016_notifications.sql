-- Phone alerts: one row per phone/browser that allowed notifications.
create table if not exists push_subscriptions (
    id          uuid primary key default gen_random_uuid(),
    employee_id uuid not null references employees(id) on delete cascade,
    endpoint    text not null unique,
    p256dh      text not null,
    auth        text not null,
    user_agent  text,
    created_at  timestamptz not null default now(),
    last_ok_at  timestamptz
);
create index if not exists idx_push_subscriptions_employee on push_subscriptions(employee_id);

-- Reminders already sent, so nobody gets the same one twice (even with several
-- app processes or a restart).
create table if not exists notification_log (
    kind        text not null,
    ref         text not null,
    employee_id uuid not null references employees(id) on delete cascade,
    sent_at     timestamptz not null default now(),
    primary key (kind, ref, employee_id)
);

-- Keys the app makes for itself (the phone-alert signing key pair).
create table if not exists app_keys (
    name       text primary key,
    value      text not null,
    created_at timestamptz not null default now()
);
