"""Self sign-up. Luxor Ops is for the cafe's own team, so anyone who signs in
with a verified email gets a staff account, never an owner one. The owner can
remove anyone; a removed person can't sign themselves back up."""
from __future__ import annotations

from typing import Optional

from .. import db
from ..people import service as people

DEFAULT_MAX_HOURS = 20


def find_any(email: str) -> Optional[dict]:
    """The employee with this email, active or not."""
    rows = db.query("select id, name, email, role, active from employees "
                    "where lower(email) = lower(%s)", (email,))
    return rows[0] if rows else None


def clean_name(name: str, email: str) -> str:
    name = " ".join((name or "").split())[:80]
    return name or email.split("@")[0]


def create_staff(email: str, name: str) -> dict:
    """A new active staff account. Pay, positions, open/close and hours are set
    by the owner on the Staff page."""
    emp_id = people.create_employee(people.default_location_id(), clean_name(name, email),
                                    email.lower(), "staff", 0, DEFAULT_MAX_HOURS, None)
    return db.query("select id, name, email, role from employees where id = %s::uuid",
                    (str(emp_id),))[0]
