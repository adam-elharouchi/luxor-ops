"""Coverage rules: one form adds a rule for several days at once, for the cafe,
the kitchen, or both. The database test uses an odd time band no real rule
uses, and removes its rows afterwards."""
from __future__ import annotations

from datetime import time

import pytest
from werkzeug.datastructures import MultiDict

from app import db
from app.people.service import default_location_id, list_positions
from app.settings import service as settings

POS = [{"id": "a", "name": "Barista"}, {"id": "b", "name": "Kitchen Staff"}, {"id": "c", "name": "Manager"}]
ODD_START, ODD_END = "03:17", "04:41"


def test_areas_are_cafe_kitchen_both_then_the_rest():
    areas = settings.coverage_areas(POS)
    assert [a[0] for a in areas] == ["cafe", "kitchen", "both", "pos:c"]
    assert dict((a[0], a[2]) for a in areas)["both"] == ["a", "b"]


def test_no_both_without_a_kitchen_position():
    assert [a[0] for a in settings.coverage_areas([POS[0]])] == ["cafe"]


def _cleanup():
    db.execute("delete from coverage_requirements where start_time=%s and end_time=%s",
               (time(3, 17), time(4, 41)))


@pytest.fixture
def real_db(app):
    if not db.ping():
        pytest.skip("No database available")
    with app.app_context():
        _cleanup()
    yield
    with app.app_context():
        _cleanup()


def test_several_days_for_both_adds_a_rule_per_day_and_area(app, real_db):
    with app.app_context():
        positions = list_positions()
        areas = {a[0]: a[2] for a in settings.coverage_areas(positions)}
        if "both" not in areas:
            pytest.skip("Needs a cafe and a kitchen position")
        form = MultiDict([("days", "0"), ("days", "2"), ("days", "4"), ("area", "both"),
                          ("start_time", ODD_START), ("end_time", ODD_END),
                          ("min_staff", "1"), ("ideal_staff", "2")])
        msg = settings.create_coverage(default_location_id(), form, positions)
        rows = db.query("select day_of_week, position_id::text as pid from coverage_requirements "
                        "where start_time=%s and end_time=%s", (time(3, 17), time(4, 41)))
        assert len(rows) == 3 * len(areas["both"])
        assert {r["day_of_week"] for r in rows} == {0, 2, 4}
        assert {r["pid"] for r in rows} == set(areas["both"])
        assert msg.startswith(f"Added {len(rows)} coverage rules")


def test_no_days_ticked_is_refused(app, real_db):
    with app.app_context():
        form = MultiDict([("area", "cafe"), ("start_time", ODD_START), ("end_time", ODD_END)])
        with pytest.raises(ValueError):
            settings.create_coverage(default_location_id(), form, list_positions())
