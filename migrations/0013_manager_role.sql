-- Managers help the owner run the cafe: everything the owner can do except see pay.
alter table employees drop constraint if exists employees_role_check;
alter table employees add constraint employees_role_check
    check (role in ('owner', 'admin', 'manager', 'staff'));
