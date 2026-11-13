"""Unit tests for the auth gating rules. No database required."""
from __future__ import annotations

from app import create_app
from app.auth.routes import dev_auth_enabled


def _app(**overrides):
    app = create_app()
    app.config.update(overrides)
    return app


def test_dev_auth_off_in_production():
    app = _app(ENV="production", SUPABASE_URL="", SUPABASE_ANON_KEY="")
    with app.test_request_context():
        assert dev_auth_enabled() is False


def test_dev_auth_off_when_supabase_configured():
    app = _app(ENV="development", SUPABASE_URL="https://x.supabase.co", SUPABASE_ANON_KEY="k")
    with app.test_request_context():
        assert dev_auth_enabled() is False


def test_dev_auth_on_in_dev_without_supabase():
    app = _app(ENV="development", SUPABASE_URL="", SUPABASE_ANON_KEY="")
    with app.test_request_context():
        assert dev_auth_enabled() is True
