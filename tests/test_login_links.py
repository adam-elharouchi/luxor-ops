"""Password sign-in, sign-up, password reset links and Google sign-in. Needs a database; each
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


PW = "correct-horse-9"


def _login(client, email, password):
    return client.post("/login", data={"_csrf": _csrf(client), "email": email, "password": password})


def _user(client):
    with client.session_transaction() as s:
        return s.get("user")


def test_password_sign_in(client, staff, app):
    from app.auth import accounts
    with app.app_context():
        accounts.set_password(staff, PW)
        assert db.query("select password_hash from employees where id=%s::uuid", (staff,))[0]["password_hash"] != PW
    _login(client, "temp-link@luxorcafe.test", "wrong-password")
    assert _user(client) is None
    r = _login(client, "TEMP-LINK@luxorcafe.test", PW)
    assert r.status_code == 302 and _user(client)["role"] == "staff"


def test_unknown_email_and_wrong_password_look_the_same(client, staff, app):
    from app.auth import accounts
    with app.app_context():
        accounts.set_password(staff, PW)
    a = _login(client, "temp-link@luxorcafe.test", "nope-nope-nope").get_data(as_text=True)
    b = _login(client, "temp-nobody@luxorcafe.test", "nope-nope-nope").get_data(as_text=True)
    assert "don&#39;t match" in a and "don&#39;t match" in b
    with app.app_context():
        db.execute("delete from login_failures where email like 'temp-%%@luxorcafe.test'")


def test_repeated_wrong_passwords_lock_the_email_for_a_while(client, staff, app):
    from app.auth import accounts
    with app.app_context():
        accounts.set_password(staff, PW)
        db.execute("delete from login_failures where email = 'temp-link@luxorcafe.test'")
    for _ in range(accounts.MAX_FAILURES):
        _login(client, "temp-link@luxorcafe.test", "wrong-password")
    page = _login(client, "temp-link@luxorcafe.test", PW).get_data(as_text=True)
    assert _user(client) is None and "Too many tries" in page
    with app.app_context():
        db.execute("delete from login_failures where email = 'temp-link@luxorcafe.test'")


def test_deactivated_staff_are_signed_out_on_their_next_request(client, staff, app):
    from conftest import sign_in
    sign_in(client, app, staff)
    assert client.get("/my/shifts").status_code == 200
    with app.app_context():
        db.execute("update employees set active = false where id = %s::uuid", (staff,))
    r = client.get("/my/shifts")
    assert r.status_code == 302 and "/login" in r.headers["Location"]
    _login(client, "temp-link@luxorcafe.test", "test-password-123")
    assert _user(client) is None                             # and can't sign back in


@pytest.fixture
def cleanup_newcomer(app):
    yield
    with app.app_context():
        db.execute("delete from employees where email like 'temp-newcomer%%@luxorcafe.test'")


def _signup(client, **form):
    data = {"_csrf": _csrf(client), "name": "  New   Person ", "email": "Temp-Newcomer@luxorcafe.test",
            "password": PW, "password2": PW}
    data.update(form)
    return client.post("/signup", data=data)


def test_sign_up_creates_a_staff_account_with_a_password(client, app, cleanup_newcomer):
    assert "Create your account" in client.get("/signup").get_data(as_text=True)
    _signup(client)
    assert _user(client)["role"] == "staff" and _user(client)["name"] == "New Person"
    client.post("/logout", data={"_csrf": _csrf(client)})
    _login(client, "temp-newcomer@luxorcafe.test", PW)
    assert _user(client)["name"] == "New Person"


def test_sign_up_checks_password_and_existing_accounts(client, app, staff, cleanup_newcomer):
    assert "at least" in _signup(client, password="short", password2="short").get_data(as_text=True)
    assert "match" in _signup(client, password2="different-pass-1").get_data(as_text=True)
    assert "already an account" in _signup(client, email="temp-link@luxorcafe.test").get_data(as_text=True)
    assert _user(client) is None


def test_removed_people_cannot_sign_themselves_back_up(client, staff, app):
    with app.app_context():
        db.execute("update employees set active = false where id = %s::uuid", (staff,))
    _signup(client, email="temp-link@luxorcafe.test")
    assert _user(client) is None


def test_forgot_password_sets_a_new_one(client, staff, app, monkeypatch):
    sent = _sent_links(monkeypatch)
    client.post("/forgot", data={"_csrf": _csrf(client), "email": "temp-link@luxorcafe.test"})
    client.post("/forgot", data={"_csrf": _csrf(client), "email": "temp-nobody@luxorcafe.test"})
    assert len(sent) == 1                                    # nothing for unknown emails
    t = re.search(r"t=([\w-]+)", sent[0][1]).group(1)
    assert "Set a new password" in client.get("/auth/verify?t=" + t).get_data(as_text=True)
    client.post("/auth/verify", data={"_csrf": _csrf(client), "t": t, "password": PW, "password2": PW})
    assert _user(client)["employee_id"] == str(staff)
    client.post("/logout", data={"_csrf": _csrf(client)})
    _login(client, "temp-link@luxorcafe.test", PW)
    assert _user(client) is not None
    again = client.post("/auth/verify", data={"_csrf": _csrf(client), "t": t, "password": PW, "password2": PW})
    assert again.status_code == 302                          # the link was single-use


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
