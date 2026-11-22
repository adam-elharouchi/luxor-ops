-- 0009_signup_links.sql
-- Open sign-up: a link can also be issued to an email that isn't on the staff
-- list yet; using it creates a staff account.
alter table login_tokens alter column employee_id drop not null;
alter table login_tokens add column if not exists email text;
alter table login_tokens drop constraint if exists login_tokens_target;
alter table login_tokens add constraint login_tokens_target
    check (employee_id is not null or email is not null);
create index if not exists idx_login_tokens_email on login_tokens(email, created_at);
