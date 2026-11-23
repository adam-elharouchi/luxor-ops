"""Reasons for changes to a published schedule, and shift offers with approval.
Needs a database; uses a week far in the future and its own people."""
from __future__ import annotations

from datetime import date, datetime, timezone

import pytest

from app import db
from app.people import service as people
from app.scheduling import offers
from conftest import sign_in

WEEK = date(2031, 12, 1)       # a Monday


@pytest.fixture(autouse=True)
def require_db(app):
    if not db.ping():
        pytest.skip("No database available")


def _cleanup():
    db.execute("delete from schedules where week_start = %s", (WEEK,))
    db.execute("delete from employees where email like 'temp-offer-%%@luxorcafe.test'")


@pytest.fixture
def world(app):
    with app.app_context():
        _cleanup()
        loc = people.default_location_id()
        ids = {k: people.create_employee(loc, f"Temp Offer {k}", f"temp-offer-{k}@luxorcafe.test", role, 18, 30, None)
               for k, role in [("owner", "owner"), ("ann", "staff"), ("ben", "staff"), ("cat", "staff")]}
        sched = db.execute("insert into schedules (location_id, week_start, status) values (%s::uuid, %s, 'published') "
                           "returning id", (loc, WEEK))[0]["id"]

        def shift(emp, day, h1, h2):
            return db.execute(
                "insert into shifts (schedule_id, employee_id, start_datetime, end_datetime) "
                "values (%s, %s::uuid, %s, %s) returning id",
                (sched, emp, datetime(2031, 12, day, h1, tzinfo=timezone.utc),
                 datetime(2031, 12, day, h2, tzinfo=timezone.utc)))[0]["id"]
        ids["sched"] = sched
        ids["ann_shift"] = shift(ids["ann"], 3, 9, 15)
        ids["cat_clash"] = shift(ids["cat"], 3, 10, 14)      # Cat is busy then
    yield ids
    with app.app_context():
        _cleanup()


def _sent(app):
    return app.extensions.get("sent_notifications", [])


def test_removing_a_published_shift_needs_a_reason(client, app, world):
    csrf = sign_in(client, app, world["owner"])
    client.post(f"/shift/{world['ann_shift']}/delete", data={"_csrf": csrf, "week": WEEK.isoformat()})
    with app.app_context():
        assert offers.get_shift(world["ann_shift"])                      # still there: no reason
    client.post(f"/shift/{world['ann_shift']}/delete",
                data={"_csrf": csrf, "week": WEEK.isoformat(), "reason": "Ann is out sick"})
    with app.app_context():
        assert offers.get_shift(world["ann_shift"]) is None
        log = offers.changes_for_employee(world["ann"], WEEK)
    assert log[0]["action"] == "removed" and log[0]["reason"] == "Ann is out sick"
    assert any(n["to"] == [str(world["ann"])] and "removed" in n["subject"] for n in _sent(app))


def test_offer_to_anyone_take_and_approve(client, app, world):
    ann = app.test_client(); ben = app.test_client(); owner = app.test_client()
    csrf = sign_in(ann, app, world["ann"])
    ann.post(f"/my/shifts/{world['ann_shift']}/offer", data={"_csrf": csrf, "week": WEEK.isoformat()})
    with app.app_context():
        offer = offers.live_offer_for_shift(world["ann_shift"])
        assert offer and offer["status"] == "open"
        # Cat already works then, so it isn't offered to her
        assert all(o["id"] != offer["id"] for o in offers.offers_open_to(world["cat"]))
    csrf_b = sign_in(ben, app, world["ben"])
    assert "take it</button>" in ben.get("/my/offers").get_data(as_text=True)
    ben.post(f"/offers/{offer['id']}/take", data={"_csrf": csrf_b})
    with app.app_context():
        assert offers.get_offer(offer["id"])["status"] == "taken"
        assert offers.get_shift(world["ann_shift"])["employee_id"] == world["ann"]   # not moved yet
    csrf_o = sign_in(owner, app, world["owner"])
    assert "Waiting for you (1)" in owner.get("/schedule/offers").get_data(as_text=True)
    owner.post(f"/offers/{offer['id']}/approve", data={"_csrf": csrf_o})
    with app.app_context():
        assert offers.get_shift(world["ann_shift"])["employee_id"] == world["ben"]
        assert offers.get_offer(offer["id"])["status"] == "approved"
        assert offers.changes_for_employee(world["ann"], WEEK)[0]["action"] == "reassigned"
    assert any("approved" in n["subject"].lower() for n in _sent(app))


def test_offer_to_a_named_coworker_and_decline(client, app, world):
    ann = app.test_client(); cat = app.test_client(); ben = app.test_client(); owner = app.test_client()
    csrf = sign_in(ann, app, world["ann"])
    ann.post(f"/my/shifts/{world['ann_shift']}/offer",
             data={"_csrf": csrf, "week": WEEK.isoformat(), "offered_to": str(world["cat"])})
    with app.app_context():
        assert offers.live_offer_for_shift(world["ann_shift"]) is None     # Cat is busy: refused
    ann.post(f"/my/shifts/{world['ann_shift']}/offer",
             data={"_csrf": csrf, "week": WEEK.isoformat(), "offered_to": str(world["ben"]), "note": "dentist"})
    with app.app_context():
        offer = offers.live_offer_for_shift(world["ann_shift"])
    assert offer["offered_to"] == world["ben"]
    sign_in(cat, app, world["cat"])
    assert "dentist" not in cat.get("/my/offers").get_data(as_text=True)    # only Ben sees it
    csrf_b = sign_in(ben, app, world["ben"])
    ben.post(f"/offers/{offer['id']}/take", data={"_csrf": csrf_b})
    csrf_o = sign_in(owner, app, world["owner"])
    owner.post(f"/offers/{offer['id']}/decline", data={"_csrf": csrf_o})
    with app.app_context():
        assert offers.get_offer(offer["id"])["status"] == "declined"
        assert offers.get_shift(world["ann_shift"])["employee_id"] == world["ann"]


def test_staff_cannot_approve(client, app, world):
    csrf = sign_in(client, app, world["ann"])
    client.post(f"/my/shifts/{world['ann_shift']}/offer", data={"_csrf": csrf, "week": WEEK.isoformat()})
    with app.app_context():
        offer = offers.live_offer_for_shift(world["ann_shift"])
    assert client.post(f"/offers/{offer['id']}/approve", data={"_csrf": csrf}).status_code == 403
