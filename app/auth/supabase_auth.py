"""Thin wrapper over Supabase Auth (GoTrue) REST endpoints.

We use Supabase only to (a) email a magic link and (b) verify the token the link
carries. We do not keep Supabase's tokens afterward — the app's own session is
authoritative. Kept to raw REST calls (no supabase-py SDK) for transparency.
"""
from __future__ import annotations

from typing import Optional

import requests
from flask import current_app

TIMEOUT = 10


def is_configured() -> bool:
    return bool(
        current_app.config.get("SUPABASE_URL")
        and current_app.config.get("SUPABASE_ANON_KEY")
    )


def _base() -> str:
    return current_app.config["SUPABASE_URL"].rstrip("/")


def _headers() -> dict:
    key = current_app.config["SUPABASE_ANON_KEY"]
    return {
        "apikey": key,
        "Authorization": f"Bearer {key}",
        "Content-Type": "application/json",
    }


def send_magic_link(email: str, redirect_to: str) -> bool:
    """Ask Supabase to email a magic link. create_user=False so only people the
    owner has already added (by email) can receive one."""
    try:
        resp = requests.post(
            f"{_base()}/auth/v1/otp",
            params={"redirect_to": redirect_to},
            headers=_headers(),
            json={"email": email, "create_user": False},
            timeout=TIMEOUT,
        )
        return resp.status_code in (200, 201)
    except requests.RequestException:
        return False


def verify_token_hash(token_hash: str, otp_type: str = "email") -> Optional[dict]:
    """Verify the token from the magic link. Returns {auth_user_id, email} or None."""
    try:
        resp = requests.post(
            f"{_base()}/auth/v1/verify",
            headers=_headers(),
            json={"type": otp_type, "token_hash": token_hash},
            timeout=TIMEOUT,
        )
    except requests.RequestException:
        return None
    if resp.status_code != 200:
        return None
    user = (resp.json() or {}).get("user") or {}
    if not user.get("id"):
        return None
    return {"auth_user_id": user["id"], "email": user.get("email", "")}
