-- 0005_ai.sql
-- Phase 4: log every Claude API call for debugging (prompts + responses).

create table if not exists ai_logs (
    id          uuid primary key default gen_random_uuid(),
    feature     text not null,                 -- 'parse_note' | 'explain_schedule'
    model       text,
    employee_id uuid references employees(id) on delete set null,
    schedule_id uuid references schedules(id) on delete set null,
    prompt      text,
    response    text,
    ok          boolean not null default true,
    error       text,
    created_at  timestamptz not null default now()
);
create index if not exists idx_ai_logs_feature on ai_logs(feature, created_at);
