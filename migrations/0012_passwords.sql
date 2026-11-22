-- Email + password sign-in. Accounts made with Google, or before passwords
-- existed, have no password until they set one with "Forgot password".
alter table employees add column if not exists password_hash text;

-- Failed password attempts, to slow down guessing. Old rows are cleared on use.
create table if not exists login_failures (
    id         bigserial primary key,
    email      text not null,
    created_at timestamptz not null default now()
);
create index if not exists login_failures_email_time on login_failures (email, created_at);
