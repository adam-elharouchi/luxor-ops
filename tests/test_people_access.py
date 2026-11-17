"""Integration tests for role gating. Skipped when no database is reachable."""
from __future__ import annotations

import pytest

from app import db
from app.auth import service


@pytest.fixture(autouse=True)
def require_db(app):
    if not db.ping():
        pytest.skip("No database available")


def _csrf(client) -> str:
    client.get("/login")
    with client.session_transaction() as sess:
        return sess.get("_csrf_token", "")


def _login_as(client, role: str):
    with client.application.app_context():
        candidates = service.login_candidates()
    emp = next((c for c in candidates if c["role"] == role), None)
    if emp is None:
        pytest.skip(f"No seeded {role} to log in as")
    token = _csrf(client)
    client.post("/login", data={"_csrf": token, "dev_employee_id": str(emp["id"])})


def test_owner_can_access_staff(client):
    _login_as(client, "owner")
    assert client.get("/staff").status_code == 200


def test_staff_cannot_access_staff(client):
    _login_as(client, "staff")
    assert client.get("/staff").status_code == 403


def test_anonymous_redirected_to_login(client):
    resp = client.get("/staff")
    assert resp.status_code in (301, 302)
    assert "/login" in resp.headers.get("Location", "")


def test_post_without_csrf_rejected(client):
    assert client.post("/login", data={"dev_employee_id": "x"}).status_code == 400


def _json_post(client, path, payload):
    with client.session_transaction() as sess:
        token = sess.get("_csrf_token", "")
    return client.post(path, json=payload, headers={"X-CSRFToken": token})


def test_promo_chat_replies_for_owner(client, monkeypatch):
    from app.ai import client as ai_client
    client.application.config.update(ANTHROPIC_API_KEY="test-key")
    monkeypatch.setattr(ai_client, "_complete", lambda s, u, m: "- Rainy-day soup and latte combo")
    monkeypatch.setattr(ai_client, "_log", lambda *a, **k: None)
    _login_as(client, "owner")
    r = _json_post(client, "/promotions/chat", {"messages": [{"role": "user", "content": "rainy day ideas"}]})
    assert r.status_code == 200 and r.get_json()["reply"].startswith("- Rainy-day")
    empty = _json_post(client, "/promotions/chat", {"messages": []})
    assert empty.status_code == 400


def test_promo_chat_reports_ai_failure(client, monkeypatch):
    from app.ai import client as ai_client
    client.application.config.update(ANTHROPIC_API_KEY="test-key")
    def boom(s, u, m):
        raise RuntimeError("down")
    monkeypatch.setattr(ai_client, "_complete", boom)
    monkeypatch.setattr(ai_client, "_log", lambda *a, **k: None)
    _login_as(client, "owner")
    r = _json_post(client, "/promotions/chat", {"messages": [{"role": "user", "content": "hi"}]})
    assert r.status_code == 503 and "error" in r.get_json()


def test_promo_chat_is_owner_only_and_needs_csrf(client):
    _login_as(client, "staff")
    assert _json_post(client, "/promotions/chat", {"messages": [{"role": "user", "content": "hi"}]}).status_code == 403
    assert client.post("/promotions/chat", json={"messages": []}).status_code == 400   # no CSRF header
