-- 0008_login_links.sql
-- One-time sign-in links ("magic links") the app emails itself. Only a hash of
-- each token is stored, so a database leak cannot be replayed as a login.
create table if not exists login_tokens (
    id          uuid primary key default gen_random_uuid(),
    employee_id uuid not null references employees(id) on delete cascade,
    token_hash  text not null unique,
    expires_at  timestamptz not null,
    used_at     timestamptz,
    created_at  timestamptz not null default now()
);
create index if not exists idx_login_tokens_emp on login_tokens(employee_id, created_at);
