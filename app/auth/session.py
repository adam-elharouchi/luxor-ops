"""The app's own signed-cookie session. After verifying identity (via Supabase
or dev-login) we store the employee here; this session is authoritative."""
from __future__ import annotations

from typing import Optional

from flask import session

from .. import db

SESSION_KEY = "user"


def login_user(employee: dict) -> None:
    session.permanent = True
    session[SESSION_KEY] = {
        "employee_id": str(employee["id"]),
        "name": employee["name"],
        "email": employee["email"],
        "role": employee["role"],
    }


def logout_user() -> None:
    session.pop(SESSION_KEY, None)


def current_user() -> Optional[dict]:
    return session.get(SESSION_KEY)


def refresh_session_user() -> None:
    """Re-check the signed-in employee against the database: sign them out if
    they were deactivated or deleted, and pick up a changed name or role. If the
    database can't be reached, keep the session as it is."""
    user = session.get(SESSION_KEY)
    if not user:
        return
    try:
        rows = db.query(
            "select id, name, email, role, active from employees where id = %s::uuid",
            (user["employee_id"],))
    except Exception:  # noqa: BLE001 — never lock everyone out on a DB blip
        return
    if not rows or not rows[0]["active"]:
        logout_user()
        return
    row = rows[0]
    if (row["role"], row["name"], row["email"]) != (user["role"], user["name"], user["email"]):
        login_user(row)
