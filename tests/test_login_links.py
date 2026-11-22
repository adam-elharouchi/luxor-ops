"""One-time email sign-in links, roles and pay privacy. Needs a database; each
test makes and removes its own employees."""
from __future__ import annotations

import re

import pytest

from app import db
from app.auth import links
from app.people import service as people


@pytest.fixture(autouse=True)
def require_db(app):
    if not db.ping():
        pytest.skip("No database available")


@pytest.fixture
def staff(app):
    with app.app_context():
        loc = people.default_location_id()
        db.execute("delete from employees where email = 'temp-link@luxorcafe.test'")
        emp_id = people.create_employee(loc, "Temp Linktest", "temp-link@luxorcafe.test",
                                        "staff", 17.5, 20, None)
    yield emp_id
    with app.app_context():
        db.execute("delete from employees where id = %s::uuid", (emp_id,))


def _csrf(client):
    client.get("/login")
    with client.session_transaction() as s:
        return s["_csrf_token"]


def _sent_links(monkeypatch):
    """Capture emails instead of sending them."""
    from app import mail
    sent = []
    monkeypatch.setattr(mail, "is_configured", lambda: True)
    monkeypatch.setattr(mail, "send", lambda to, subject, text: sent.append((to, text)) or True)
    return sent


def test_link_works_once_and_only_while_valid(app, staff):
    with app.app_context():
        token = links.issue(staff)
        assert links.peek(token)["employee"]["id"] is not None   # peeking doesn't use it up
        assert links.consume(token)["employee"]["email"] == "temp-link@luxorcafe.test"
        assert links.consume(token) is None                  # second use fails
        expired = links.issue(staff)
        db.execute("update login_tokens set expires_at = now() - interval '1 minute' "
                   "where employee_id = %s::uuid and used_at is null", (staff,))
        assert links.consume(expired) is None
        assert links.consume("not-a-real-token") is None


def test_link_dies_when_employee_is_deactivated(app, staff):
    with app.app_context():
        token = links.issue(staff)
        db.execute("update employees set active = false where id = %s::uuid", (staff,))
        assert links.peek(token) is None and links.consume(token) is None


def test_requests_are_rate_limited(app, staff):
    with app.app_context():
        got = [links.issue(staff) for _ in range(links.MAX_LINKS_PER_HOUR + 2)]
        assert all(got[:links.MAX_LINKS_PER_HOUR]) and got[-1] is None


def test_known_and_new_emails_get_the_same_page(client, staff, monkeypatch):
    sent = _sent_links(monkeypatch)
    token = _csrf(client)
    known = client.post("/login", data={"_csrf": token, "email": "TEMP-LINK@luxorcafe.test"})
    new = client.post("/login", data={"_csrf": token, "email": "temp-newcomer@luxorcafe.test"})
    assert known.status_code == new.status_code == 200
    assert "Check your email" in known.get_data(as_text=True)
    assert "Check your email" in new.get_data(as_text=True)
    assert [to for to, _ in sent] == ["temp-link@luxorcafe.test", "temp-newcomer@luxorcafe.test"]
    assert "sign in" in sent[0][1] and "create your Luxor Ops account" in sent[1][1]


def test_full_email_sign_in_flow(client, staff, monkeypatch):
    sent = _sent_links(monkeypatch)
    client.post("/login", data={"_csrf": _csrf(client), "email": "temp-link@luxorcafe.test"})
    url = re.search(r"https?://\S+", sent[0][1]).group(0)
    path = url.split("://", 1)[1].split("/", 1)[1]
    t = path.split("t=", 1)[1]

    confirm = client.get("/" + path)                         # opening the link doesn't sign in
    assert confirm.status_code == 200 and "Sign in as Temp Linktest" in confirm.get_data(as_text=True)
    with client.session_transaction() as s:
        assert "user" not in s

    done = client.post("/auth/verify", data={"_csrf": s["_csrf_token"], "t": t})
    assert done.status_code == 302
    with client.session_transaction() as s:
        assert s["user"]["role"] == "staff"

    home = client.get("/").get_data(as_text=True)
    assert "17.5" not in home and "Rate" not in home        # staff never see pay
    assert client.get("/staff").status_code == 403           # owner pages stay closed

    client.post("/logout", data={"_csrf": s["_csrf_token"]})
    again = client.post("/auth/verify", data={"_csrf": _csrf(client), "t": t})
    with client.session_transaction() as s2:
        assert "user" not in s2                              # the link was single-use


def test_deactivated_staff_are_signed_out_on_their_next_request(client, staff, app):
    with app.app_context():
        token = links.issue(staff)
    client.post("/auth/verify", data={"_csrf": _csrf(client), "t": token})
    assert client.get("/my/shifts").status_code == 200
    with app.app_context():
        db.execute("update employees set active = false where id = %s::uuid", (staff,))
    r = client.get("/my/shifts")
    assert r.status_code == 302 and "/login" in r.headers["Location"]



@pytest.fixture
def cleanup_newcomer(app):
    yield
    with app.app_context():
        db.execute("delete from employees where email like 'temp-newcomer%%@luxorcafe.test'")
        db.execute("delete from login_tokens where email like 'temp-newcomer%%@luxorcafe.test'")


def test_email_sign_up_creates_a_staff_account(client, app, monkeypatch, cleanup_newcomer):
    sent = _sent_links(monkeypatch)
    client.post("/login", data={"_csrf": _csrf(client), "email": "Temp-Newcomer@luxorcafe.test"})
    t = sent[0][1].split("t=", 1)[1].split()[0]
    page = client.get("/auth/verify?t=" + t).get_data(as_text=True)
    assert "Create your account" in page
    with client.session_transaction() as s:
        csrf = s["_csrf_token"]
    client.post("/auth/verify", data={"_csrf": csrf, "t": t, "name": "  New   Person "})
    with client.session_transaction() as s:
        assert s["user"]["role"] == "staff" and s["user"]["name"] == "New Person"
    with app.app_context():
        row = db.query("select role, active from employees where email = 'temp-newcomer@luxorcafe.test'")
        assert row and row[0]["role"] == "staff" and row[0]["active"]


def test_removed_people_cannot_sign_themselves_back_up(client, staff, app, monkeypatch):
    sent = _sent_links(monkeypatch)
    with app.app_context():
        db.execute("update employees set active = false where id = %s::uuid", (staff,))
    client.post("/login", data={"_csrf": _csrf(client), "email": "temp-link@luxorcafe.test"})
    assert sent == []                                        # no link for a removed person


def _fake_google(monkeypatch, email, verified=True, name="Gina Google"):
    import requests

    class R:
        def __init__(self, data):
            self.status_code, self._d = 200, data

        def json(self):
            return self._d

    monkeypatch.setattr(requests, "post", lambda *a, **k: R({"access_token": "x"}))
    monkeypatch.setattr(requests, "get", lambda *a, **k: R(
        {"email": email, "email_verified": verified, "name": name}))


def _google_sign_in(client):
    start = client.get("/auth/google")
    state = start.headers["Location"].split("state=", 1)[1].split("&")[0]
    return client.get(f"/auth/google/callback?state={state}&code=abc")


def test_google_sign_in_matches_the_staff_list(client, app, staff, monkeypatch):
    app.config.update(GOOGLE_CLIENT_ID="id", GOOGLE_CLIENT_SECRET="secret")
    assert "Continue with Google" in client.get("/login").get_data(as_text=True)
    _fake_google(monkeypatch, "TEMP-LINK@luxorcafe.test")
    assert _google_sign_in(client).status_code == 302
    with client.session_transaction() as s:
        assert s["user"]["employee_id"] == str(staff)


def test_google_sign_up_creates_staff_and_rejects_unverified(client, app, monkeypatch, cleanup_newcomer):
    app.config.update(GOOGLE_CLIENT_ID="id", GOOGLE_CLIENT_SECRET="secret")
    _fake_google(monkeypatch, "temp-newcomer2@luxorcafe.test", verified=False)
    _google_sign_in(client)
    with client.session_transaction() as s:
        assert "user" not in s
    _fake_google(monkeypatch, "temp-newcomer2@luxorcafe.test", name="Gina Google")
    _google_sign_in(client)
    with client.session_transaction() as s:
        assert s["user"]["role"] == "staff" and s["user"]["name"] == "Gina Google"


def test_google_callback_rejects_a_forged_state(client, app):
    app.config.update(GOOGLE_CLIENT_ID="id", GOOGLE_CLIENT_SECRET="secret")
    client.get("/auth/google")
    r = client.get("/auth/google/callback?state=forged&code=abc")
    with client.session_transaction() as s:
        assert "user" not in s
    assert r.status_code == 302
