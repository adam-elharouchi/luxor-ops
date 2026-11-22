"""Super-admin: owner-level access plus "view as" anyone. Needs a database;
creates and removes its own people."""
from __future__ import annotations

import pytest

from app import db
from app.people import service as people


@pytest.fixture(autouse=True)
def require_db(app):
    if not db.ping():
        pytest.skip("No database available")


@pytest.fixture
def team(app):
    with app.app_context():
        loc = people.default_location_id()
        db.execute("delete from employees where email like 'temp-admin-%%@luxorcafe.test'")
        ids = {
            "admin": people.create_employee(loc, "Temp Admin", "temp-admin-a@luxorcafe.test", "staff", 0, 20, None),
            "staff": people.create_employee(loc, "Temp Staffer", "temp-admin-s@luxorcafe.test", "staff", 21.5, 20, None),
        }
        db.execute("update employees set role='admin' where id=%s::uuid", (ids["admin"],))
    yield ids
    with app.app_context():
        db.execute("delete from employees where email like 'temp-admin-%%@luxorcafe.test'")


def _csrf(client):
    client.get("/login")
    with client.session_transaction() as s:
        return s["_csrf_token"]


def _sign_in(client, app, emp_id):
    from app.auth import links
    with app.app_context():
        token = links.issue(emp_id)
    client.post("/auth/verify", data={"_csrf": _csrf(client), "t": token})


def test_admin_has_owner_access_and_view_as(client, app, team):
    _sign_in(client, app, team["admin"])
    assert client.get("/staff").status_code == 200
    assert client.get("/admin/view-as").status_code == 200


def test_view_as_staff_shows_exactly_the_staff_view_then_returns(client, app, team):
    _sign_in(client, app, team["admin"])
    with client.session_transaction() as s:
        csrf = s["_csrf_token"]
    client.post("/admin/view-as", data={"_csrf": csrf, "employee_id": str(team["staff"])})
    home = client.get("/").get_data(as_text=True)
    assert "Viewing as" in home and "Temp Staffer" in home and "21.5" not in home
    assert client.get("/staff").status_code == 403            # staff permissions apply
    assert client.get("/admin/view-as").status_code == 403    # no nesting while viewing
    client.post("/admin/stop", data={"_csrf": csrf})
    with client.session_transaction() as s:
        assert s["user"]["role"] == "admin" and "impersonator" not in s
    assert client.get("/staff").status_code == 200


def test_only_the_admin_can_view_as(client, app, team):
    _sign_in(client, app, team["staff"])
    with client.session_transaction() as s:
        csrf = s["_csrf_token"]
    assert client.get("/admin/view-as").status_code == 403
    assert client.post("/admin/view-as", data={"_csrf": csrf, "employee_id": str(team["admin"])}).status_code == 403


def test_admin_role_survives_staff_edits_and_cannot_be_deactivated(client, app, team):
    with app.app_context():
        db.execute("update employees set role='owner' where id=%s::uuid", (team["staff"],))
    _sign_in(client, app, team["staff"])                      # an owner edits the admin
    with client.session_transaction() as s:
        csrf = s["_csrf_token"]
    r = client.post(f"/staff/{team['admin']}", data={
        "_csrf": csrf, "name": "Temp Admin", "email": "temp-admin-a@luxorcafe.test",
        "role": "staff", "hourly_rate": "0", "max_hours_per_week": "20"})
    assert r.status_code == 302                               # the edit was accepted
    with app.app_context():
        assert db.query("select role from employees where id=%s::uuid", (team["admin"],))[0]["role"] == "admin"
    client.post(f"/staff/{team['admin']}/toggle-active", data={"_csrf": csrf})
    with app.app_context():
        row = db.query("select role, active from employees where id=%s::uuid", (team["admin"],))[0]
    assert row["role"] == "admin" and row["active"] is True


def test_sign_up_never_creates_an_admin(app):
    from app.auth import accounts
    with app.app_context():
        emp = accounts.create_staff("temp-admin-new@luxorcafe.test", "New")
        assert emp["role"] == "staff"
