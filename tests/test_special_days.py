"""Holidays and one-off hours override the weekly hours for the schedule.
Needs a database; uses a week far in the future and cleans up after itself."""
from __future__ import annotations

from datetime import date

import pytest
from werkzeug.datastructures import MultiDict

from app import db
from app.people.service import default_location_id
from app.scheduling import service as sched
from app.settings import service as settings

WEEK = date(2031, 11, 24)          # a Monday
THU, SAT = date(2031, 11, 27), date(2031, 11, 29)


@pytest.fixture(autouse=True)
def require_db(app):
    if not db.ping():
        pytest.skip("No database available")
    with app.app_context():
        db.execute("delete from special_days where day >= %s and day < %s", (WEEK, date(2031, 12, 1)))
    yield
    with app.app_context():
        db.execute("delete from special_days where day >= %s and day < %s", (WEEK, date(2031, 12, 1)))


def test_closed_day_and_short_day_reach_the_scheduler(app):
    with app.app_context():
        loc = default_location_id()
        assert settings.save_special_day(loc, MultiDict({"day": THU.isoformat(), "closed": "on",
                                                         "note": "Thanksgiving"})) is None
        assert settings.save_special_day(loc, MultiDict({"day": SAT.isoformat(), "open": "10:00",
                                                         "close": "14:00"})) is None
        hours = settings.week_hours(loc, WEEK)
        assert hours[3]["open_time"] is None and hours[3]["note"] == "Thanksgiving"

        inp = sched.build_engine_input(loc, WEEK)
        days = {o.day_of_week: o for o in inp.operating}
        assert 3 not in days
        assert all(c.day_of_week != 3 for c in inp.coverage)
        if 5 in days:
            assert (days[5].open_min, days[5].close_min) == (600, 840)
            assert all(600 <= c.start_min and c.end_min <= 840 for c in inp.coverage if c.day_of_week == 5)


def test_bad_hours_are_refused(app):
    with app.app_context():
        loc = default_location_id()
        err = settings.save_special_day(loc, MultiDict({"day": SAT.isoformat(), "open": "14:00", "close": "10:00"}))
        assert err and not settings.week_hours(loc, WEEK)[5]["special"]


def test_settings_page_adds_a_closed_day(client, app):
    from conftest import sign_in
    from app.people import service as people
    with app.app_context():
        db.execute("delete from employees where email = 'temp-special-owner@luxorcafe.test'")
        owner = people.create_employee(default_location_id(), "Temp Special Owner",
                                       "temp-special-owner@luxorcafe.test", "owner", 0, 20, None)
    try:
        csrf = sign_in(client, app, owner)
        client.post("/settings/special-days", data={"_csrf": csrf, "day": THU.isoformat(), "closed": "on"})
        with app.app_context():
            assert settings.week_hours(default_location_id(), WEEK)[3]["special"]
        page = client.get(f"/schedule?week={WEEK.isoformat()}").get_data(as_text=True)
        assert "Special hours this week" in page and "closed" in page
    finally:
        with app.app_context():
            db.execute("delete from employees where id = %s::uuid", (owner,))
