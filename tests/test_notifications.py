"""Phone-alert sign-up and availability reminders. Needs a database."""
from __future__ import annotations

import json
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

import pytest

from app import db, reminders
from app.people import service as people
from conftest import sign_in

NY = ZoneInfo("America/New_York")


@pytest.fixture(autouse=True)
def require_db(app):
    if not db.ping():
        pytest.skip("No database available")


@pytest.fixture
def person(app):
    with app.app_context():
        db.execute("delete from employees where email = 'temp-notify@luxorcafe.test'")
        emp = people.create_employee(people.default_location_id(), "Temp Notify", "temp-notify@luxorcafe.test",
                                     "staff", 18, 20, None)
    yield emp
    with app.app_context():
        db.execute("delete from employees where id=%s::uuid", (emp,))


def test_push_key_and_subscription(client, app, person):
    csrf = sign_in(client, app, person)
    key = client.get("/push/key").get_json()["key"]
    assert len(key) > 80                                      # an uncompressed P-256 public key
    assert client.get("/push/key").get_json()["key"] == key   # stable
    sub = {"endpoint": "https://push.example.test/abc123", "keys": {"p256dh": "x" * 20, "auth": "y" * 10}}
    r = client.post("/push/subscribe", data=json.dumps(sub), content_type="application/json", headers={"X-CSRFToken": csrf})
    assert r.status_code == 200
    with app.app_context():
        assert db.query("select 1 from push_subscriptions where employee_id=%s::uuid", (person,))
    bad = client.post("/push/subscribe", data=json.dumps({"endpoint": "http://evil"}), content_type="application/json",
                      headers={"X-CSRFToken": csrf})
    assert bad.status_code == 400


def test_deadline_maths():
    settings = {"submission_deadline_dow": 3, "submission_deadline_time": time(18, 0)}   # Thursday 6pm
    now = datetime(2031, 12, 2, 12, 0, tzinfo=NY)                                         # Tue Dec 2
    week, deadline = reminders.upcoming(now, settings, NY)
    assert week == date(2031, 12, 8) and deadline == datetime(2031, 12, 4, 18, 0, tzinfo=NY)
    assert reminders.upcoming(now, {"submission_deadline_dow": None, "submission_deadline_time": None}, NY) is None


def test_reminders_go_out_once(app, person, monkeypatch):
    settings = {"submission_deadline_dow": 3, "submission_deadline_time": time(18, 0)}
    from app.settings import service as settings_service
    monkeypatch.setattr(settings_service, "get_app_settings", lambda loc: settings)
    now = datetime(2031, 12, 4, 8, 0, tzinfo=NY)              # 10 hours before: the 24h reminder is due
    with app.app_context():
        db.execute("delete from notification_log where ref = '2031-12-08'")
        first = reminders.run_once(now)
        second = reminders.run_once(now)
        sent = [n for n in app.extensions.get("sent_notifications", []) if str(person) in n["to"]]
        db.execute("delete from notification_log where ref = '2031-12-08'")
    assert first >= 1 and second == 0
    assert len(sent) == 1 and "availability" in sent[0]["subject"].lower()
