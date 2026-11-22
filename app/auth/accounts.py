"""Accounts: sign-up, passwords and sign-in checks.

Luxor Ops is for the cafe's own team, so anyone can create an account and gets
a staff account, never an owner one. The owner can remove anyone; a removed
person can't sign in or sign themselves back up.

Passwords are stored only as salted PBKDF2 hashes. Repeated wrong passwords for
one email are slowed down (MAX_FAILURES per FAILURE_WINDOW_MINUTES).
"""
from __future__ import annotations

from typing import Optional

from werkzeug.security import check_password_hash, generate_password_hash

from .. import db
from ..people import service as people

DEFAULT_MAX_HOURS = 20
MIN_PASSWORD = 8
MAX_FAILURES = 10
FAILURE_WINDOW_MINUTES = 15
_HASH_METHOD = "pbkdf2:sha256:600000"


def find_any(email: str) -> Optional[dict]:
    """The employee with this email, active or not."""
    rows = db.query("select id, name, email, role, active from employees "
                    "where lower(email) = lower(%s)", (email,))
    return rows[0] if rows else None


def clean_email(email: str) -> str:
    return (email or "").strip().lower()[:254]


def clean_name(name: str, email: str) -> str:
    name = " ".join((name or "").split())[:80]
    return name or email.split("@")[0]


def password_problem(password: str) -> Optional[str]:
    if len(password or "") < MIN_PASSWORD:
        return f"Use at least {MIN_PASSWORD} characters for your password."
    if len(password) > 200:
        return "That password is too long."
    return None


def set_password(employee_id, password: str) -> None:
    db.execute("update employees set password_hash = %s where id = %s::uuid",
               (generate_password_hash(password, method=_HASH_METHOD), str(employee_id)))


def create_staff(email: str, name: str, password: Optional[str] = None) -> dict:
    """A new active staff account. Pay, positions, open/close and hours are set
    by the owner on the Staff page."""
    emp_id = people.create_employee(people.default_location_id(), clean_name(name, email),
                                    email.lower(), "staff", 0, DEFAULT_MAX_HOURS, None)
    if password:
        set_password(emp_id, password)
    return db.query("select id, name, email, role from employees where id = %s::uuid",
                    (str(emp_id),))[0]


# ---- signing in with a password ------------------------------------------------

def too_many_failures(email: str) -> bool:
    n = db.query("select count(*) as n from login_failures where email = %s "
                 "and created_at > now() - make_interval(mins => %s)",
                 (email, FAILURE_WINDOW_MINUTES))[0]["n"]
    return n >= MAX_FAILURES


def _record_failure(email: str) -> None:
    db.execute("delete from login_failures where created_at < now() - interval '1 day'")
    db.execute("insert into login_failures (email) values (%s)", (email,))


def check_login(email: str, password: str) -> tuple:
    """(employee, None) on success, else (None, reason) where reason is
    "locked", "removed" or "wrong". Unknown emails and wrong passwords give the
    same answer, so the form can't be used to find out who has an account."""
    if too_many_failures(email):
        return None, "locked"
    rows = db.query("select id, name, email, role, active, password_hash from employees "
                    "where lower(email) = lower(%s)", (email,))
    row = rows[0] if rows else None
    if not row or not row["password_hash"] or not check_password_hash(row["password_hash"], password or ""):
        _record_failure(email)
        return None, "wrong"
    if not row["active"]:
        return None, "removed"
    db.execute("delete from login_failures where email = %s", (email,))
    return {k: row[k] for k in ("id", "name", "email", "role")}, None
