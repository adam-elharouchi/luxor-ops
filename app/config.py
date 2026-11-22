"""Configuration, read from environment variables (12-factor).

Values are read at call time (after .env is loaded) rather than captured at
import time, so load_dotenv() in the app factory takes effect.
"""
from __future__ import annotations

import os


def build_config() -> dict:
    env = os.environ.get("FLASK_ENV", "production")
    return {
        # Phase 0 (required now)
        "SECRET_KEY": os.environ.get("SECRET_KEY", "dev-insecure-change-me"),
        "DATABASE_URL": os.environ.get("DATABASE_URL", "").strip(),
        "ENV": env,
        # Optional: when set, the whole site asks for this code first (see access.py).
        "DEMO_ACCESS_CODE": os.environ.get("DEMO_ACCESS_CODE", "").strip(),
        "DEBUG": env == "development",
        # Sign in with Google (OAuth client from Google Cloud Console).
        "GOOGLE_CLIENT_ID": os.environ.get("GOOGLE_CLIENT_ID", "").strip(),
        "GOOGLE_CLIENT_SECRET": os.environ.get("GOOGLE_CLIENT_SECRET", "").strip(),
        # Outgoing email (sign-in links, reminders). Any SMTP provider.
        "SMTP_HOST": os.environ.get("SMTP_HOST", "").strip(),
        "SMTP_PORT": os.environ.get("SMTP_PORT", "587").strip(),
        "SMTP_USERNAME": os.environ.get("SMTP_USERNAME", "").strip(),
        # All whitespace removed: Gmail shows app passwords in groups of four
        # ("abcd efgh ijkl mnop") and people paste them that way.
        "SMTP_PASSWORD": "".join(os.environ.get("SMTP_PASSWORD", "").split()),
        "MAIL_FROM": os.environ.get("MAIL_FROM", "").strip(),
        # AI layer (Phase 4, optional). Set ONE key; Anthropic wins if both are
        # present. GOOGLE_API_KEY is accepted as an alias for GEMINI_API_KEY.
        # Stripped: a key pasted into a dashboard easily picks up a space or
        # newline, which HTTP rejects in a header and every AI call then fails.
        "ANTHROPIC_API_KEY": os.environ.get("ANTHROPIC_API_KEY", "").strip(),
        "GEMINI_API_KEY": os.environ.get("GEMINI_API_KEY", os.environ.get("GOOGLE_API_KEY", "")).strip(),
    }
