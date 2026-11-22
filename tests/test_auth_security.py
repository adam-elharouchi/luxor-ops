"""Unit tests for the auth gating rules. No database required."""
from __future__ import annotations

from app import create_app
from app.auth.routes import dev_auth_enabled, email_auth_ready


def _app(**overrides):
    app = create_app()
    app.config.update(overrides)
    return app


def test_dev_auth_off_in_production():
    app = _app(ENV="production")
    with app.test_request_context():
        assert dev_auth_enabled() is False


def test_dev_auth_on_outside_production():
    app = _app(ENV="development")
    with app.test_request_context():
        assert dev_auth_enabled() is True


def test_production_without_email_sender_has_no_sign_in():
    app = _app(ENV="production", SMTP_HOST="", MAIL_FROM="")
    with app.test_request_context():
        assert email_auth_ready() is False
    app = _app(ENV="production", SMTP_HOST="smtp.example.com", MAIL_FROM="Luxor <a@b.c>")
    with app.test_request_context():
        assert email_auth_ready() is True


def test_production_login_page_never_offers_pick_a_name():
    client = _app(ENV="production", SMTP_HOST="smtp.example.com", MAIL_FROM="Luxor <a@b.c>",
                  TESTING=True).test_client()
    page = client.get("/login").get_data(as_text=True)
    assert "dev_employee_id" not in page and 'name="email"' in page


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


def test_gmail_style_app_password_spaces_are_removed(monkeypatch):
    monkeypatch.setenv("SMTP_PASSWORD", " abcd efgh ijkl mnop\n")
    from app.config import build_config
    assert build_config()["SMTP_PASSWORD"] == "abcdefghijklmnop"
