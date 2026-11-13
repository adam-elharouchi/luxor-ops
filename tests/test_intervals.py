"""Unit tests for the pure interval + period helpers. No database required."""
from __future__ import annotations

from datetime import date

from app.availability.intervals import compress_slots, subtract_intervals
from app.availability.service import next_monday, period_range


def test_subtract_no_overlap():
    assert subtract_intervals([(60, 120)], [(200, 300)]) == [(60, 120)]


def test_subtract_full_cover():
    assert subtract_intervals([(60, 120)], [(0, 200)]) == []


def test_subtract_middle_splits():
    assert subtract_intervals([(60, 180)], [(100, 140)]) == [(60, 100), (140, 180)]


def test_subtract_edges():
    assert subtract_intervals([(60, 180)], [(60, 90)]) == [(90, 180)]
    assert subtract_intervals([(60, 180)], [(150, 180)]) == [(60, 150)]


def test_compress_merges_consecutive():
    # slots 0,1,2 available (base 420, 30-min) -> one block 07:00-08:30
    prefs = {0: "available", 1: "available", 2: "available"}
    assert compress_slots(prefs, 30, 420) == [(420, 510, "available")]


def test_compress_splits_on_gap_and_preference():
    prefs = {0: "available", 1: "available", 3: "preferred", 4: "preferred"}
    assert compress_slots(prefs, 30, 420) == [
        (420, 480, "available"),
        (510, 570, "preferred"),
    ]


def test_period_range_weekly_snaps_to_monday():
    # 2026-11-18 is a Wednesday -> week is Mon 16th .. Sun 22nd
    start, end = period_range("weekly", date(2026, 11, 18), {})
    assert start == date(2026, 11, 16)
    assert end == date(2026, 11, 22)


def test_period_range_monthly():
    start, end = period_range("monthly", date(2026, 11, 18), {})
    assert start == date(2026, 11, 1)
    assert end == date(2026, 11, 30)


def test_period_range_semester_uses_settings():
    settings = {"semester_start": date(2026, 8, 25), "semester_end": date(2026, 12, 15)}
    start, end = period_range("semester", date(2026, 11, 18), settings)
    assert (start, end) == (date(2026, 8, 25), date(2026, 12, 15))


def test_next_monday_is_future_monday():
    nm = next_monday(date(2026, 11, 16))  # a Monday
    assert nm == date(2026, 11, 23)
    assert nm.weekday() == 0
