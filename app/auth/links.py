"""One-time sign-in links.

A link carries a random token. Only its SHA-256 is stored; a token works once,
for TOKEN_TTL_MINUTES. A link is either for an existing employee (sign in) or
for a new email (sign up: using it creates a staff account). Requests are
limited per person so the form can't be used to flood someone's inbox.
"""
from __future__ import annotations

import hashlib
import secrets
from typing import Optional

from .. import db

TOKEN_TTL_MINUTES = 20
MAX_LINKS_PER_HOUR = 5


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _new(employee_id=None, email=None) -> Optional[str]:
    if employee_id:
        where, arg = "employee_id = %s::uuid", str(employee_id)
    else:
        where, arg = "email = %s", email
    recent = db.query(
        f"select count(*) as n from login_tokens where {where} "
        "and created_at > now() - interval '1 hour'", (arg,))[0]["n"]
    if recent >= MAX_LINKS_PER_HOUR:
        return None
    token = secrets.token_urlsafe(32)
    db.execute(
        "insert into login_tokens (employee_id, email, token_hash, expires_at) "
        "values (%s::uuid, %s, %s, now() + make_interval(mins => %s))",
        (str(employee_id) if employee_id else None, None if employee_id else email,
         _hash(token), TOKEN_TTL_MINUTES))
    return token


def issue(employee_id) -> Optional[str]:
    """A sign-in token for an existing employee, or None if they asked too often."""
    return _new(employee_id=employee_id)


def issue_signup(email: str) -> Optional[str]:
    """A sign-up token for an email not on the staff list, or None if rate-limited."""
    return _new(email=email.lower())


def _resolve(row) -> Optional[dict]:
    """{"employee": active employee or None, "signup_email": str or None}."""
    if row is None:
        return None
    if row["employee_id"]:
        emp = db.query("select id, name, email, role from employees "
                       "where id = %s::uuid and active", (row["employee_id"],))
        return {"employee": emp[0], "signup_email": None} if emp else None
    return {"employee": None, "signup_email": row["email"]}


def peek(token: str) -> Optional[dict]:
    """What a still-valid token is for, without using it up."""
    if not token:
        return None
    rows = db.query("select employee_id, email from login_tokens where token_hash = %s "
                    "and used_at is null and expires_at > now()", (_hash(token),))
    return _resolve(rows[0] if rows else None)


def consume(token: str) -> Optional[dict]:
    """Use the token up. None if invalid, expired, already used, or its employee
    is no longer active."""
    if not token:
        return None
    rows = db.execute("update login_tokens set used_at = now() where token_hash = %s "
                      "and used_at is null and expires_at > now() "
                      "returning employee_id, email", (_hash(token),))
    return _resolve(rows[0] if rows else None)
