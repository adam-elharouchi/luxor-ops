"""Sign in with Google (OpenID Connect, authorization-code flow).

Kept to plain HTTPS calls (no SDK). The user's identity comes from Google's
userinfo endpoint, called with the access token our server just received from
Google directly, so there is no token to verify by hand. Only a verified email
is accepted.
"""
from __future__ import annotations

from typing import Optional
from urllib.parse import urlencode

import requests
from flask import current_app

AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
USERINFO_URL = "https://openidconnect.googleapis.com/v1/userinfo"
TIMEOUT = 10


def is_configured() -> bool:
    cfg = current_app.config
    return bool(cfg.get("GOOGLE_CLIENT_ID") and cfg.get("GOOGLE_CLIENT_SECRET"))


def authorize_url(redirect_uri: str, state: str) -> str:
    return AUTH_URL + "?" + urlencode({
        "client_id": current_app.config["GOOGLE_CLIENT_ID"],
        "redirect_uri": redirect_uri,
        "response_type": "code",
        "scope": "openid email profile",
        "state": state,
        "prompt": "select_account",
    })


def identity(code: str, redirect_uri: str) -> Optional[dict]:
    """Exchange the code and return {"email", "name"} for a verified email, or None."""
    cfg = current_app.config
    try:
        tok = requests.post(TOKEN_URL, data={
            "code": code,
            "client_id": cfg["GOOGLE_CLIENT_ID"],
            "client_secret": cfg["GOOGLE_CLIENT_SECRET"],
            "redirect_uri": redirect_uri,
            "grant_type": "authorization_code",
        }, timeout=TIMEOUT)
        if tok.status_code != 200:
            return None
        info = requests.get(USERINFO_URL, timeout=TIMEOUT, headers={
            "Authorization": "Bearer " + tok.json().get("access_token", "")})
        if info.status_code != 200:
            return None
        data = info.json()
    except (requests.RequestException, ValueError):
        return None
    if not data.get("email") or data.get("email_verified") is not True:
        return None
    return {"email": data["email"].lower(), "name": data.get("name") or ""}
