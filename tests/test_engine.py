"""Tests for the pure scheduling engine (no database). Covers the invariants the
spec requires before moving on."""
from __future__ import annotations

from app.scheduling.engine import (
    CoverageReq, EmployeeInput, EngineInput, LockedShift, OperatingDay, ShiftRules, solve,
)


def H(h):
    return int(h * 60)


def emp(eid, days, start_h, end_h, pref="available", can_open=False, can_close=False,
        max_h=40, min_h=None, positions=("Barista",)):
    avail = {d: [(H(start_h), H(end_h), pref)] for d in days}
    return EmployeeInput(eid, eid, max_h, min_h, can_open, can_close, list(positions), avail)


def op_days(days, open_h=7, close_h=19):
    return [OperatingDay(d, H(open_h), H(close_h)) for d in days]


def cov(day, start_h, end_h, mn=1, ideal=1, position="Barista"):
    return CoverageReq(day, H(start_h), H(end_h), position, mn, ideal)


def _within_availability(s, employees):
    e = next(x for x in employees if x.id == s.employee_id)
    for ws, we, _p in e.availability.get(s.day_of_week, []):
        if s.start_min >= ws and s.end_min <= we:
            return True
    return False


def test_never_schedules_outside_availability():
    e = emp("A", [0], 8, 12)  # Mon 08:00-12:00 only
    inp = EngineInput(employees=[e], coverage=[cov(0, 8, 11)], operating=op_days([0]))
    res = solve(inp)
    assert res.shifts
    assert all(_within_availability(s, [e]) for s in res.shifts)


def test_no_two_shifts_same_day_and_respects_max_days():
    e = emp("A", [0, 1, 2, 3, 4], 7, 19, max_h=40)
    cover = [cov(d, 9, 17) for d in range(5)]
    inp = EngineInput(employees=[e], coverage=cover, operating=op_days(range(5)),
                      rules=ShiftRules(max_days_per_week=3))
    res = solve(inp)
    days = [s.day_of_week for s in res.shifts]
    assert len(days) == len(set(days))          # at most one shift per day
    assert len(set(days)) <= 3                   # max_days respected


def test_respects_max_hours():
    e = emp("A", [0, 1, 2, 3, 4], 7, 19, max_h=10)  # cap 10h/week
    cover = [cov(d, 9, 17) for d in range(5)]
    inp = EngineInput(employees=[e], coverage=cover, operating=op_days(range(5)))
    res = solve(inp)
    total = sum((s.end_min - s.start_min) / 60 for s in res.shifts)
    assert total <= 10.0 + 1e-9


def test_rest_rule_respected():
    # Mon closes 23:00, Tue opens 05:00 -> overnight gap 6h < 10h rest.
    e = emp("A", [0, 1], 5, 23)
    inp = EngineInput(
        employees=[e],
        coverage=[cov(0, 20, 23), cov(1, 5, 8)],
        operating=[OperatingDay(0, H(5), H(23)), OperatingDay(1, H(5), H(23))],
        rules=ShiftRules(min_rest_hours=10),
    )
    res = solve(inp)
    by_day = {s.day_of_week: s for s in res.shifts}
    if 0 in by_day and 1 in by_day:
        gap = (1440 - by_day[0].end_min) + by_day[1].start_min
        assert gap >= H(10)


def test_opener_requires_can_open():
    a = emp("A", [0], 7, 13, can_open=True)    # can open
    b = emp("B", [0], 7, 13, can_open=False)   # cannot
    inp = EngineInput(employees=[a, b], coverage=[cov(0, 7, 13, mn=1)], operating=op_days([0]))
    res = solve(inp)
    openers = [s for s in res.shifts if s.start_min == H(7)]
    assert any(s.employee_id == "A" and s.is_opener for s in openers)
    assert not any(u.reason.startswith("no can_open") for u in res.unfilled)


def test_feasible_coverage_is_fully_filled():
    staff = [emp(f"E{i}", range(5), 7, 19, can_open=True, can_close=True) for i in range(4)]
    cover = [cov(d, 9, 15, mn=1, ideal=1) for d in range(5)]
    inp = EngineInput(employees=staff, coverage=cover, operating=op_days(range(5)))
    res = solve(inp)
    assert res.unfilled == []


def test_equal_availability_hours_spread_within_one_shift():
    staff = [emp(f"E{i}", range(5), 7, 19, max_h=40) for i in range(4)]
    cover = [cov(d, 10, 14, mn=1, ideal=1) for d in range(4)]  # 4 days x 4h = 16h
    inp = EngineInput(employees=staff, coverage=cover, operating=op_days(range(5)))
    res = solve(inp)
    hours = {e.id: 0.0 for e in staff}
    for s in res.shifts:
        hours[s.employee_id] += (s.end_min - s.start_min) / 60
    spread = max(hours.values()) - min(hours.values())
    assert spread <= inp.rules.max_shift_hours


def test_locked_shift_survives():
    e = emp("A", [0, 1], 7, 19)
    locked = LockedShift("A", "Barista", 0, H(9), H(12), is_opener=False, is_closer=False)
    inp = EngineInput(employees=[e], coverage=[cov(1, 9, 12)], operating=op_days([0, 1]),
                      locked=[locked])
    res = solve(inp)
    kept = [s for s in res.shifts if s.locked]
    assert len(kept) == 1
    k = kept[0]
    assert (k.employee_id, k.day_of_week, k.start_min, k.end_min) == ("A", 0, H(9), H(12))


def test_infeasible_returns_partial_and_reasons():
    e = emp("A", [0], 9, 17)
    # Needs 2 baristas but only one employee exists.
    inp = EngineInput(employees=[e], coverage=[cov(0, 9, 17, mn=2, ideal=2)],
                      operating=op_days([0]))
    res = solve(inp)
    assert res.status in ("OPTIMAL", "FEASIBLE")   # no exception, not INFEASIBLE
    assert res.unfilled                            # reasons reported
    assert any(u.needed > u.got for u in res.unfilled)


def test_time_limit_too_short_still_returns_a_schedule():
    """On a slow or throttled CPU the time limit can expire before the solver has
    any solution. The engine must then fall back to the first solution it can
    reach rather than hand back an empty schedule."""
    days = list(range(7))
    employees = [emp(f"E{i:02d}", days, 7, 19, can_open=True, can_close=True) for i in range(20)]
    inp = EngineInput(employees=employees, coverage=[cov(d, 7, 19, mn=2, ideal=2) for d in days],
                      operating=op_days(days), time_limit_seconds=0.01)
    res = solve(inp)
    assert res.status in ("OPTIMAL", "FEASIBLE")
    assert res.shifts
    assert all(_within_availability(s, employees) for s in res.shifts)
