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


# ---- access code gate (no database required) --------------------------------

def test_no_access_code_configured_leaves_site_open():
    client = _app(DEMO_ACCESS_CODE="").test_client()
    assert client.get("/login").status_code == 200


def test_access_code_blocks_every_page_until_entered():
    client = _app(DEMO_ACCESS_CODE="let-me-in", TESTING=True).test_client()
    for path in ("/", "/login", "/schedule", "/staff"):
        r = client.get(path)
        assert r.status_code == 302 and r.headers["Location"].startswith("/access"), path
    assert client.get("/healthz").status_code == 200      # health check stays public

    page = client.get("/access?next=/login")
    assert page.status_code == 200
    with client.session_transaction() as s:
        token = s["_csrf_token"]

    wrong = client.post("/access", data={"_csrf": token, "code": "nope", "next": "/login"})
    assert wrong.status_code == 403
    assert client.get("/login").status_code == 302          # still locked

    ok = client.post("/access", data={"_csrf": token, "code": "let-me-in", "next": "/login"})
    assert ok.status_code == 302 and ok.headers["Location"] == "/login"
    assert client.get("/login").status_code == 200          # now through to the app


def test_access_code_redirect_target_stays_on_site():
    client = _app(DEMO_ACCESS_CODE="let-me-in", TESTING=True).test_client()
    client.get("/access")
    with client.session_transaction() as s:
        token = s["_csrf_token"]
    r = client.post("/access", data={"_csrf": token, "code": "let-me-in", "next": "//evil.example"})
    assert r.headers["Location"] == "/"
