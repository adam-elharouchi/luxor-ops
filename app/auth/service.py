"""Mapping between Supabase identities and employee records."""
from __future__ import annotations

from typing import Optional

from .. import db


def get_by_auth_id(auth_user_id: str) -> Optional[dict]:
    rows = db.query(
        "select * from employees where auth_user_id = %s::uuid and active", (auth_user_id,)
    )
    return rows[0] if rows else None


def get_by_email(email: str) -> Optional[dict]:
    rows = db.query(
        "select * from employees where lower(email) = lower(%s) and active", (email,)
    )
    return rows[0] if rows else None


def bind_auth_user(employee_id, auth_user_id) -> None:
    db.execute(
        "update employees set auth_user_id = %s::uuid where id = %s::uuid",
        (auth_user_id, employee_id),
    )


def resolve_login(email: str, auth_user_id: Optional[str]) -> Optional[dict]:
    """Return the active employee for this identity, binding auth_user_id on the
    first login. Unknown email -> None (access denied; the owner invites first)."""
    emp = get_by_auth_id(auth_user_id) if auth_user_id else None
    if emp is None and email:
        emp = get_by_email(email)
        if emp and auth_user_id and not emp.get("auth_user_id"):
            bind_auth_user(emp["id"], auth_user_id)
    return emp


def login_candidates() -> list:
    """Active employees offered in the dev-login picker."""
    return db.query(
        "select id, name, email, role from employees where active order by role desc, name"
    )
