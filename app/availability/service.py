"""Availability + time-off data access and the availability resolver.

`resolve_availability(employee_id, date)` is the function the Phase 3 scheduling
engine will call to get a person's available windows for a day.
"""
from __future__ import annotations

from datetime import date, datetime, time, timedelta
from typing import Optional

from .. import db
from .intervals import min_to_time, subtract_intervals, time_to_min  # noqa: F401 (subtract reused in tests)

DEFAULT_START_MIN = 7 * 60
DEFAULT_END_MIN = 19 * 60
DEFAULT_SLOT_MINUTES = 30


# ---- date helpers ----------------------------------------------------------

def next_monday(today: Optional[date] = None) -> date:
    today = today or date.today()
    return today + timedelta(days=7 - today.weekday())  # always next week's Monday


def period_range(period_type: str, ref: date, settings: dict):
    if period_type == "weekly":
        start = ref - timedelta(days=ref.weekday())
        return start, start + timedelta(days=6)
    if period_type == "monthly":
        start = ref.replace(day=1)
        nxt = start.replace(year=start.year + 1, month=1) if start.month == 12 \
            else start.replace(month=start.month + 1)
        return start, nxt - timedelta(days=1)
    # semester
    start = settings.get("semester_start") or ref
    end = settings.get("semester_end") or (ref + timedelta(days=120))
    return start, end


# ---- grid geometry ---------------------------------------------------------

def grid_geometry(location_id) -> dict:
    """The painting grid's bounds: earliest open -> latest close across operating
    hours, at shift_rules.slot_minutes."""
    rows = db.query(
        "select open_time, close_time from operating_hours "
        "where location_id=%s::uuid and open_time is not null and close_time is not null",
        (location_id,),
    )
    srule = db.query("select slot_minutes from shift_rules where location_id=%s::uuid", (location_id,))
    slot_minutes = srule[0]["slot_minutes"] if srule else DEFAULT_SLOT_MINUTES
    if rows:
        start_min = min(time_to_min(r["open_time"]) for r in rows)
        end_min = max(time_to_min(r["close_time"]) for r in rows)
    else:
        start_min, end_min = DEFAULT_START_MIN, DEFAULT_END_MIN
    n_slots = max(1, -(-(end_min - start_min) // slot_minutes))  # ceil division
    return {"start_min": start_min, "end_min": end_min,
            "slot_minutes": slot_minutes, "n_slots": n_slots}


# ---- saving + reading sets -------------------------------------------------

def _current_set_id(employee_id, target: date):
    rows = db.query(
        """
        select id from availability_sets
        where employee_id=%s::uuid and status='active'
          and effective_from <= %s and effective_to >= %s
        order by created_at desc limit 1
        """,
        (employee_id, target, target),
    )
    return rows[0]["id"] if rows else None


def current_blocks(employee_id, ref: date) -> list:
    """Blocks of the set currently in effect on `ref` (for grid prefill)."""
    set_id = _current_set_id(employee_id, ref)
    if not set_id:
        return []
    return db.query(
        "select day_of_week, start_time, end_time, preference "
        "from availability_blocks where availability_set_id=%s order by day_of_week, start_time",
        (set_id,),
    )


def save_availability_set(employee_id, period_type, eff_from, eff_to, note, blocks):
    """blocks: list of (day_of_week, start_min, end_min, preference). Older active
    sets fully covered by [eff_from, eff_to] are superseded; the resolver always
    prefers the newest active set covering a date."""
    db.execute(
        """
        update availability_sets set status='superseded'
        where employee_id=%s::uuid and status='active'
          and effective_from >= %s and effective_to <= %s
        """,
        (employee_id, eff_from, eff_to),
    )
    rows = db.execute(
        """
        insert into availability_sets (employee_id, period_type, effective_from, effective_to, note, status)
        values (%s::uuid, %s, %s, %s, %s, 'active') returning id
        """,
        (employee_id, period_type, eff_from, eff_to, note or None),
    )
    set_id = rows[0]["id"]
    for dow, start_min, end_min, pref in blocks:
        db.execute(
            """
            insert into availability_blocks (availability_set_id, day_of_week, start_time, end_time, preference)
            values (%s, %s, %s, %s, %s)
            """,
            (set_id, dow, min_to_time(start_min), min_to_time(end_min), pref),
        )
    return set_id


# ---- the resolver (shared with Phase 3) ------------------------------------

def _is_day_off(employee_id, target: date) -> bool:
    rows = db.query(
        """
        select 1 from time_off
        where employee_id=%s::uuid and status='approved'
          and start_datetime < (%s::date + interval '1 day') and end_datetime > %s::date
        limit 1
        """,
        (employee_id, target, target),
    )
    return bool(rows)


def resolve_availability(employee_id, target: date) -> list:
    """Available windows for `employee_id` on `target`: blocks from the newest
    active set covering the date, with approved whole-day time-off removed.
    Returns [(start_time, end_time, preference)]."""
    if _is_day_off(employee_id, target):
        return []
    set_id = _current_set_id(employee_id, target)
    if not set_id:
        return []
    rows = db.query(
        "select start_time, end_time, preference from availability_blocks "
        "where availability_set_id=%s and day_of_week=%s order by start_time",
        (set_id, target.weekday()),
    )
    return [(r["start_time"], r["end_time"], r["preference"]) for r in rows]


def resolve_availability_bulk(employee_ids, dates) -> dict:
    """`resolve_availability` for many employees and dates at once: the same
    rules in three queries total instead of three per (employee, date). The
    scheduler uses this, because a week for the whole roster is ~500 round trips
    one pair at a time, which is too slow against a remote database.

    Returns {str(employee_id): {date: [(start_time, end_time, preference)]}};
    pairs with no available windows are left out."""
    emp_ids = [str(e) for e in employee_ids]
    dates = list(dates)
    if not emp_ids or not dates:
        return {}

    off = {
        (str(r["employee_id"]), r["day"])
        for r in db.query(
            """
            select distinct t.employee_id, d.day
            from time_off t
            join unnest(%s::date[]) as d(day)
              on t.start_datetime < (d.day + interval '1 day') and t.end_datetime > d.day
            where t.employee_id = any(%s::uuid[]) and t.status='approved'
            """,
            (dates, emp_ids),
        )
    }
    set_for = {
        (str(r["employee_id"]), r["day"]): r["set_id"]
        for r in db.query(
            """
            select distinct on (s.employee_id, d.day) s.employee_id, d.day, s.id as set_id
            from availability_sets s
            join unnest(%s::date[]) as d(day)
              on s.effective_from <= d.day and s.effective_to >= d.day
            where s.employee_id = any(%s::uuid[]) and s.status='active'
            order by s.employee_id, d.day, s.created_at desc
            """,
            (dates, emp_ids),
        )
    }
    blocks: dict = {}
    set_ids = list(set(set_for.values()))
    if set_ids:
        for r in db.query(
            "select availability_set_id, day_of_week, start_time, end_time, preference "
            "from availability_blocks where availability_set_id = any(%s) order by start_time",
            (set_ids,),
        ):
            blocks.setdefault((r["availability_set_id"], r["day_of_week"]), []).append(
                (r["start_time"], r["end_time"], r["preference"]))

    out: dict = {}
    for (emp, day), set_id in set_for.items():
        if (emp, day) in off:
            continue
        windows = blocks.get((set_id, day.weekday()))
        if windows:
            out.setdefault(emp, {})[day] = windows
    return out


# ---- owner dashboard -------------------------------------------------------

def submitted_ids(week_start) -> set:
    """Everyone who has availability covering that week, in one query."""
    rows = db.query("select distinct employee_id from availability_sets where status='active' "
                    "and effective_from <= %s and effective_to >= %s", (week_start, week_start))
    return {str(r["employee_id"]) for r in rows}

def submission_status(location_id) -> dict:
    week = next_monday()
    staff = db.query(
        "select id, name from employees where active and role in ('staff', 'manager') and location_id=%s::uuid order by name",
        (location_id,),
    )
    rows = []
    for s in staff:
        got = db.query(
            """
            select period_type, note, effective_from, effective_to from availability_sets
            where employee_id=%s::uuid and status='active'
              and effective_from <= %s and effective_to >= %s
            order by created_at desc limit 1
            """,
            (s["id"], week, week),
        )
        rows.append({"name": s["name"], "submitted": bool(got), "set": got[0] if got else None})
    return {"week_start": week, "rows": rows}


# ---- time off --------------------------------------------------------------

def create_time_off(employee_id, start_dt: datetime, end_dt: datetime, reason: str) -> None:
    db.execute(
        "insert into time_off (employee_id, start_datetime, end_datetime, reason) values (%s::uuid, %s, %s, %s)",
        (employee_id, start_dt, end_dt, reason or None),
    )


def list_time_off(employee_id) -> list:
    return db.query(
        "select * from time_off where employee_id=%s::uuid order by start_datetime desc",
        (employee_id,),
    )


def list_pending_time_off(location_id) -> list:
    return db.query(
        """
        select t.id, t.start_datetime, t.end_datetime, t.reason, e.name
        from time_off t join employees e on e.id = t.employee_id
        where e.location_id=%s::uuid and t.status='requested'
        order by t.start_datetime
        """,
        (location_id,),
    )


def set_time_off_status(time_off_id, status: str) -> None:
    db.execute("update time_off set status=%s where id=%s::uuid", (status, time_off_id))
