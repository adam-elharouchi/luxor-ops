"""Managers run the cafe like the owner, but never see or set pay and can't
change the owner's account. Needs a database; makes and removes its own people."""
from __future__ import annotations

import pytest

from app import db
from app.people import service as people
from conftest import sign_in


@pytest.fixture(autouse=True)
def require_db(app):
    if not db.ping():
        pytest.skip("No database available")


@pytest.fixture
def team(app):
    with app.app_context():
        db.execute("delete from employees where email like 'temp-mgr-%%@luxorcafe.test'")
        loc = people.default_location_id()
        ids = {k: people.create_employee(loc, f"Temp Mgr {k}", f"temp-mgr-{k}@luxorcafe.test", role, 23.5, 20, None)
               for k, role in [("manager", "manager"), ("owner", "owner"), ("staff", "staff")]}
    yield ids
    with app.app_context():
        db.execute("delete from employees where email like 'temp-mgr-%%@luxorcafe.test'")


def test_manager_runs_the_cafe_but_never_sees_pay(client, app, team):
    sign_in(client, app, team["manager"])
    for page in ("/", "/schedule", "/staff", "/availability", "/inventory/ingredients", "/settings", "/promotions"):
        assert client.get(page).status_code == 200, page
    roster = client.get("/staff").get_data(as_text=True)
    assert "23.50" not in roster and "Hourly rate" not in roster
    edit = client.get(f"/staff/{team['staff']}/edit").get_data(as_text=True)
    assert "hourly_rate" not in edit and 'value="owner"' not in edit


def test_manager_save_keeps_pay_and_cannot_make_owners(client, app, team):
    csrf = sign_in(client, app, team["manager"])
    client.post(f"/staff/{team['staff']}", data={
        "_csrf": csrf, "name": "Temp Mgr staff", "email": "temp-mgr-staff@luxorcafe.test",
        "role": "owner", "hourly_rate": "99", "max_hours_per_week": "20"})
    with app.app_context():
        row = db.query("select role, hourly_rate from employees where id=%s::uuid", (team["staff"],))[0]
    assert row["role"] == "staff" and float(row["hourly_rate"]) == 23.5


def test_manager_cannot_touch_the_owner(client, app, team):
    csrf = sign_in(client, app, team["manager"])
    client.post(f"/staff/{team['owner']}/delete", data={"_csrf": csrf})
    client.post(f"/staff/{team['owner']}/toggle-active", data={"_csrf": csrf})
    with app.app_context():
        row = db.query("select active from employees where id=%s::uuid", (team["owner"],))
    assert row and row[0]["active"]


def test_owner_can_make_a_manager(client, app, team):
    csrf = sign_in(client, app, team["owner"])
    client.post(f"/staff/{team['staff']}", data={
        "_csrf": csrf, "name": "Temp Mgr staff", "email": "temp-mgr-staff@luxorcafe.test",
        "role": "manager", "hourly_rate": "23.5", "max_hours_per_week": "20"})
    with app.app_context():
        assert db.query("select role from employees where id=%s::uuid", (team["staff"],))[0]["role"] == "manager"


def test_pay_page_is_owner_only_and_adds_up(client, app, team):
    from datetime import date, datetime, timezone
    wk = date(2031, 12, 8)
    with app.app_context():
        db.execute("delete from schedules where week_start=%s", (wk,))
        loc = people.default_location_id()
        sid = db.execute("insert into schedules (location_id, week_start, status) values (%s::uuid, %s, 'published') "
                         "returning id", (loc, wk))[0]["id"]
        for d in (8, 9):
            db.execute("insert into shifts (schedule_id, employee_id, start_datetime, end_datetime) values (%s, %s::uuid, %s, %s)",
                       (sid, team["staff"], datetime(2031, 12, d, 9, tzinfo=timezone.utc), datetime(2031, 12, d, 13, tzinfo=timezone.utc)))
        p = people.pay_for_week(loc, wk)
        db.execute("delete from schedules where week_start=%s", (wk,))
    assert p["total_hours"] == 8 and p["total_pay"] == 188.0              # 8h x $23.50
    sign_in(client, app, team["manager"])
    assert client.get("/staff/pay").status_code == 403
    owner = app.test_client()
    sign_in(owner, app, team["owner"])
    assert owner.get(f"/staff/pay?week={wk.isoformat()}").status_code == 200
