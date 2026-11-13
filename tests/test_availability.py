"""Integration tests for the availability resolver. Skipped without a database.
Self-contained (they create and clean up their own employee), so they don't
depend on which roster is seeded."""
from __future__ import annotations

from datetime import date, time

import pytest

from app import db
from app.availability import service as av
from app.people import service as people


@pytest.fixture(autouse=True)
def require_db(app):
    if not db.ping():
        pytest.skip("No database available")


def _temp_employee(email, name):
    loc = people.default_location_id()
    db.execute("delete from employees where email=%s", (email,))
    return people.create_employee(loc, name, email, "staff", 10.0, 20, None)


def test_resolver_returns_saved_block():
    emp = _temp_employee("temp-resolve-one@luxorcafe.test", "Temp Resolve One")
    try:
        av.save_availability_set(emp, "semester", date(2026, 8, 25), date(2026, 12, 15),
                                 "x", [(0, 7 * 60, 13 * 60, "preferred")])  # Mon 07:00-13:00
        res = av.resolve_availability(emp, date(2026, 11, 16))  # a Monday
        assert (time(7, 0), time(13, 0), "preferred") in res
    finally:
        db.execute("delete from employees where id=%s::uuid", (emp,))


def test_resolver_approved_timeoff_blocks_day():
    emp = _temp_employee("temp-resolve-off@luxorcafe.test", "Temp Resolve Off")
    try:
        av.save_availability_set(emp, "semester", date(2026, 8, 25), date(2026, 12, 15),
                                 "x", [(0, 7 * 60, 13 * 60, "available")])
        db.execute(
            "insert into time_off (employee_id, start_datetime, end_datetime, status) "
            "values (%s::uuid, %s::timestamptz, %s::timestamptz, 'approved')",
            (emp, "2026-11-16 00:00", "2026-11-16 23:59"),
        )
        assert av.resolve_availability(emp, date(2026, 11, 16)) == []  # Monday is off
    finally:
        db.execute("delete from employees where id=%s::uuid", (emp,))


def test_save_supersedes_and_newest_wins():
    emp = _temp_employee("temp-resolver@luxorcafe.test", "Temp Resolver")
    try:
        rng = (date(2026, 8, 25), date(2026, 12, 15))
        av.save_availability_set(emp, "semester", *rng, "A", [(0, 480, 600, "available")])
        av.save_availability_set(emp, "semester", *rng, "B", [(0, 720, 840, "preferred")])

        assert av.resolve_availability(emp, date(2026, 11, 16)) == [
            (time(12, 0), time(14, 0), "preferred")
        ]
        n = db.query(
            "select count(*) as n from availability_sets where employee_id=%s::uuid and status='active'",
            (emp,),
        )[0]["n"]
        assert n == 1
    finally:
        db.execute("delete from employees where id=%s::uuid", (emp,))
