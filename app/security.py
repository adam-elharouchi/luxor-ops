"""CSRF protection: a per-session token checked on every mutating request.

Lightweight and explainable (no Flask-WTF). Templates render the token with the
`csrf_token()` helper exposed by the context processor; forms post it as a hidden
`_csrf` field (HTMX may send it as the X-CSRFToken header).
"""
from __future__ import annotations

import hmac
import secrets

from flask import abort, request, session

CSRF_SESSION_KEY = "_csrf_token"
SAFE_METHODS = {"GET", "HEAD", "OPTIONS", "TRACE"}


def csrf_token() -> str:
    token = session.get(CSRF_SESSION_KEY)
    if not token:
        token = secrets.token_urlsafe(32)
        session[CSRF_SESSION_KEY] = token
    return token


def _submitted_token() -> str:
    return request.form.get("_csrf") or request.headers.get("X-CSRFToken", "")


def validate_csrf() -> None:
    expected = session.get(CSRF_SESSION_KEY, "")
    submitted = _submitted_token()
    if not expected or not submitted or not hmac.compare_digest(expected, submitted):
        abort(400, description="Invalid or missing CSRF token.")


def register_csrf(app) -> None:
    @app.before_request
    def _csrf_guard():
        if request.method not in SAFE_METHODS:
            validate_csrf()
