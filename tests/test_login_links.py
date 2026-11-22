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
        assert links.peek(token)["id"] is not None          # peeking doesn't use it up
        assert links.consume(token)["email"] == "temp-link@luxorcafe.test"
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


def test_unknown_email_gets_the_same_answer_and_no_email(client, staff, monkeypatch):
    sent = _sent_links(monkeypatch)
    token = _csrf(client)
    known = client.post("/login", data={"_csrf": token, "email": "TEMP-LINK@luxorcafe.test"})
    unknown = client.post("/login", data={"_csrf": token, "email": "stranger@example.com"})
    assert known.status_code == unknown.status_code == 200
    assert "Check your email" in known.get_data(as_text=True)
    assert "Check your email" in unknown.get_data(as_text=True)
    assert [to for to, _ in sent] == ["temp-link@luxorcafe.test"]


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
