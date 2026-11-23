"""The app's own signed-cookie session. After verifying identity (via Supabase
or dev-login) we store the employee here; this session is authoritative."""
from __future__ import annotations

from typing import Optional

from flask import session

from .. import db

SESSION_KEY = "user"
IMPERSONATOR_KEY = "impersonator"   # the admin's own identity while viewing as someone
OWNER_ROLES = ("owner", "admin", "manager")   # run the cafe
PAY_ROLES = ("owner", "admin")                 # also see and set pay


def can_see_pay(user) -> bool:
    return bool(user) and user.get("role") in PAY_ROLES


def _snapshot(employee: dict) -> dict:
    return {
        "employee_id": str(employee["id"]),
        "name": employee["name"],
        "email": employee["email"],
        "role": employee["role"],
    }


def login_user(employee: dict) -> None:
    session.permanent = True
    session[SESSION_KEY] = _snapshot(employee)


def logout_user() -> None:
    session.pop(SESSION_KEY, None)
    session.pop(IMPERSONATOR_KEY, None)


def impersonator() -> Optional[dict]:
    """The admin behind the current view, when an admin is viewing as someone."""
    return session.get(IMPERSONATOR_KEY)


def start_impersonation(target: dict) -> None:
    session[IMPERSONATOR_KEY] = session[SESSION_KEY]
    login_user(target)


def stop_impersonation() -> None:
    admin = session.pop(IMPERSONATOR_KEY, None)
    if admin:
        session[SESSION_KEY] = admin


def current_user() -> Optional[dict]:
    return session.get(SESSION_KEY)


def refresh_session_user() -> None:
    """Re-check the signed-in employee against the database: sign them out if
    they were deactivated or deleted, and pick up a changed name or role. If the
    database can't be reached, keep the session as it is."""
    user = session.get(SESSION_KEY)
    if not user:
        return
    admin = session.get(IMPERSONATOR_KEY)
    ids = [user["employee_id"]] + ([admin["employee_id"]] if admin else [])
    try:
        rows = {str(r["id"]): r for r in db.query(
            "select id, name, email, role, active from employees where id = any(%s::uuid[])",
            (ids,))}
    except Exception:  # noqa: BLE001 — never lock everyone out on a DB blip
        return
    if admin:
        a = rows.get(admin["employee_id"])
        if not a or not a["active"] or a["role"] != "admin":
            logout_user()                 # the admin lost access: end everything
            return
        session[IMPERSONATOR_KEY] = _snapshot(a)
    row = rows.get(user["employee_id"])
    if not row or not row["active"]:
        if admin:
            stop_impersonation()          # the person being viewed was removed
        else:
            logout_user()
        return
    if (row["role"], row["name"], row["email"]) != (user["role"], user["name"], user["email"]):
        login_user(row)
