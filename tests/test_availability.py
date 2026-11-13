"""Integration tests for the availability resolver. Skipped without a database.
Assumes the sample seed has been applied."""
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


def _emp_id(email):
    rows = db.query("select id from employees where email=%s", (email,))
    return rows[0]["id"] if rows else None


def test_resolver_returns_seeded_block():
    carla = _emp_id("carla@luxorcafe.test")
    if not carla:
        pytest.skip("seed not applied")
    # Carla: Monday 07:00-13:00 preferred (2026-11-16 is a Monday in the semester)
    res = av.resolve_availability(carla, date(2026, 11, 16))
    assert (time(7, 0), time(13, 0), "preferred") in res


def test_resolver_approved_timeoff_blocks_day():
    gabe = _emp_id("gabe@luxorcafe.test")
    if not gabe:
        pytest.skip("seed not applied")
    # Gabe has approved time off 2026-11-26..28; that Thursday resolves empty.
    assert av.resolve_availability(gabe, date(2026, 11, 26)) == []


def test_save_supersedes_and_newest_wins():
    loc = people.default_location_id()
    emp_id = people.create_employee(loc, "Temp Resolver", "temp-resolver@luxorcafe.test",
                                    "staff", 10.0, 20, None)
    try:
        rng = (date(2026, 8, 25), date(2026, 12, 15))
        av.save_availability_set(emp_id, "semester", *rng, "A", [(0, 480, 600, "available")])
        av.save_availability_set(emp_id, "semester", *rng, "B", [(0, 720, 840, "preferred")])

        # Newest set (B) wins on the Monday.
        assert av.resolve_availability(emp_id, date(2026, 11, 16)) == [
            (time(12, 0), time(14, 0), "preferred")
        ]
        # A is superseded -> exactly one active set remains.
        n = db.query(
            "select count(*) as n from availability_sets where employee_id=%s::uuid and status='active'",
            (emp_id,),
        )[0]["n"]
        assert n == 1
    finally:
        db.execute("delete from employees where id=%s::uuid", (emp_id,))
