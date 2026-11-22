"""One-time sign-in links.

A link carries a random token. Only its SHA-256 is stored; a token works once,
for TOKEN_TTL_MINUTES, and only for an employee who is still active. Requests
are limited per person so the form can't be used to flood someone's inbox.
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


def issue(employee_id) -> Optional[str]:
    """A new token for this employee, or None if they asked too often."""
    recent = db.query(
        "select count(*) as n from login_tokens where employee_id=%s::uuid "
        "and created_at > now() - interval '1 hour'", (str(employee_id),))[0]["n"]
    if recent >= MAX_LINKS_PER_HOUR:
        return None
    token = secrets.token_urlsafe(32)
    db.execute(
        "insert into login_tokens (employee_id, token_hash, expires_at) "
        "values (%s::uuid, %s, now() + make_interval(mins => %s))",
        (str(employee_id), _hash(token), TOKEN_TTL_MINUTES))
    return token


_VALID = """
    from login_tokens t join employees e on e.id = t.employee_id
    where t.token_hash = %s and t.used_at is null and t.expires_at > now() and e.active
"""


def peek(token: str) -> Optional[dict]:
    """The employee a still-valid token belongs to, without using it up."""
    if not token:
        return None
    rows = db.query("select e.id, e.name, e.email, e.role " + _VALID, (_hash(token),))
    return rows[0] if rows else None


def consume(token: str) -> Optional[dict]:
    """Use the token up and return its employee, or None if it is invalid,
    expired, already used, or the employee is no longer active."""
    if not token:
        return None
    rows = db.execute(
        """
        update login_tokens t set used_at = now()
        from employees e
        where e.id = t.employee_id and t.token_hash = %s
          and t.used_at is null and t.expires_at > now() and e.active
        returning e.id, e.name, e.email, e.role
        """, (_hash(token),))
    return rows[0] if rows else None
