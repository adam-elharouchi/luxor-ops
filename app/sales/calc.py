"""Pure sales/labor math for the dashboard."""
from __future__ import annotations

from typing import Optional


def timesheet_hours(clock_in, clock_out, break_minutes=0) -> float:
    if not clock_in or not clock_out:
        return 0.0
    mins = (clock_out - clock_in).total_seconds() / 60 - (break_minutes or 0)
    return max(0.0, mins / 60)


def labor_cost(hours, hourly_rate) -> float:
    return round(float(hours) * float(hourly_rate), 2)


def pct(numerator, denominator) -> Optional[float]:
    """Percentage, or None when there's no denominator."""
    if not denominator:
        return None
    return round(100.0 * float(numerator) / float(denominator), 1)


def staffing_flag(staff_on_clock, orders, orders_per_staff) -> str:
    """'under' = too few on clock for the order volume, 'over' = too many."""
    if orders_per_staff <= 0:
        return "ok"
    ideal = orders / orders_per_staff
    if staff_on_clock + 0.5 < ideal:
        return "under"
    if staff_on_clock > ideal + 1.0:
        return "over"
    return "ok"
