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
        # Supabase Auth (Phase 1)
        "SUPABASE_URL": os.environ.get("SUPABASE_URL", ""),
        "SUPABASE_ANON_KEY": os.environ.get("SUPABASE_ANON_KEY", ""),
        "SUPABASE_SERVICE_ROLE_KEY": os.environ.get("SUPABASE_SERVICE_ROLE_KEY", ""),
        # AI layer (Phase 4, optional). Set ONE key; Anthropic wins if both are
        # present. GOOGLE_API_KEY is accepted as an alias for GEMINI_API_KEY.
        # Stripped: a key pasted into a dashboard easily picks up a space or
        # newline, which HTTP rejects in a header and every AI call then fails.
        "ANTHROPIC_API_KEY": os.environ.get("ANTHROPIC_API_KEY", "").strip(),
        "GEMINI_API_KEY": os.environ.get("GEMINI_API_KEY", os.environ.get("GOOGLE_API_KEY", "")).strip(),
    }
