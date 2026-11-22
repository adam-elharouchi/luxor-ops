-- 0010_admin_role.sql
-- A super-admin role: everything an owner can do, plus "view as" any team
-- member. Granted only directly in the database, never through sign-up or the
-- Staff screen.
alter table employees drop constraint if exists employees_role_check;
alter table employees add constraint employees_role_check
    check (role in ('owner', 'staff', 'admin'));
