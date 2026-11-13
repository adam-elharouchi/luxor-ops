"""The app's own signed-cookie session. After verifying identity (via Supabase
or dev-login) we store the employee here; this session is authoritative."""
from __future__ import annotations

from typing import Optional

from flask import session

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
