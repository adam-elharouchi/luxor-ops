"""Owner settings data access: operating hours, shift rules, coverage
requirements, and app settings (semester dates + submission deadline).

Save functions accept the posted form (a MultiDict) and parse it here.
"""
from __future__ import annotations

from datetime import date, datetime
from typing import Optional

from .. import db

DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]

DEFAULT_SHIFT_RULES = {
    "min_shift_hours": 3, "max_shift_hours": 8, "slot_minutes": 30,
    "max_days_per_week": 5, "min_rest_hours_between_shifts": 10,
}


# ---- parsing helpers -------------------------------------------------------

def _time(s: str):
    s = (s or "").strip()
    return datetime.strptime(s, "%H:%M").time() if s else None


def _date(s: str):
    s = (s or "").strip()
    return date.fromisoformat(s) if s else None


def _int(s, default: Optional[int] = None):
    try:
        return int(s)
    except (TypeError, ValueError):
        return default


def _num(s, default: float = 0.0):
    try:
        return float(s)
    except (TypeError, ValueError):
        return default


# ---- operating hours -------------------------------------------------------

def get_operating_hours(location_id) -> list:
    rows = db.query(
        "select day_of_week, open_time, close_time from operating_hours where location_id=%s::uuid",
        (location_id,),
    )
    by_dow = {r["day_of_week"]: r for r in rows}
    out = []
    for d in range(7):
        r = by_dow.get(d) or {}
        out.append({"day_of_week": d, "label": DAYS[d],
                    "open_time": r.get("open_time"), "close_time": r.get("close_time")})
    return out


def save_operating_hours(location_id, form) -> None:
    for dow in range(7):
        closed = form.get(f"closed_{dow}") == "on"
        open_t = None if closed else _time(form.get(f"open_{dow}"))
        close_t = None if closed else _time(form.get(f"close_{dow}"))
        db.execute(
            """
            insert into operating_hours (location_id, day_of_week, open_time, close_time)
            values (%s::uuid, %s, %s, %s)
            on conflict (location_id, day_of_week) do update set
                open_time=excluded.open_time, close_time=excluded.close_time
            """,
            (location_id, dow, open_t, close_t),
        )


# ---- shift rules -----------------------------------------------------------

def get_shift_rules(location_id) -> dict:
    rows = db.query("select * from shift_rules where location_id=%s::uuid", (location_id,))
    return rows[0] if rows else dict(DEFAULT_SHIFT_RULES)


def save_shift_rules(location_id, form) -> None:
    db.execute(
        """
        insert into shift_rules
            (location_id, min_shift_hours, max_shift_hours, slot_minutes,
             max_days_per_week, min_rest_hours_between_shifts)
        values (%s::uuid, %s, %s, %s, %s, %s)
        on conflict (location_id) do update set
            min_shift_hours=excluded.min_shift_hours,
            max_shift_hours=excluded.max_shift_hours,
            slot_minutes=excluded.slot_minutes,
            max_days_per_week=excluded.max_days_per_week,
            min_rest_hours_between_shifts=excluded.min_rest_hours_between_shifts
        """,
        (location_id, _num(form.get("min_shift_hours"), 3), _num(form.get("max_shift_hours"), 8),
         _int(form.get("slot_minutes"), 30), _int(form.get("max_days_per_week"), 5),
         _num(form.get("min_rest_hours_between_shifts"), 10)),
    )


# ---- app settings (semester + deadline) ------------------------------------

def get_app_settings(location_id) -> dict:
    rows = db.query("select * from app_settings where location_id=%s::uuid", (location_id,))
    return rows[0] if rows else {
        "semester_start": None, "semester_end": None,
        "submission_deadline_dow": None, "submission_deadline_time": None,
    }


def save_app_settings(location_id, form) -> None:
    db.execute(
        """
        insert into app_settings
            (location_id, semester_start, semester_end, submission_deadline_dow, submission_deadline_time)
        values (%s::uuid, %s, %s, %s, %s)
        on conflict (location_id) do update set
            semester_start=excluded.semester_start, semester_end=excluded.semester_end,
            submission_deadline_dow=excluded.submission_deadline_dow,
            submission_deadline_time=excluded.submission_deadline_time
        """,
        (location_id, _date(form.get("semester_start")), _date(form.get("semester_end")),
         _int(form.get("submission_deadline_dow")), _time(form.get("submission_deadline_time"))),
    )


# ---- coverage requirements -------------------------------------------------

def list_coverage(location_id) -> list:
    return db.query(
        """
        select c.id, c.day_of_week, c.start_time, c.end_time, c.min_staff, c.ideal_staff,
               p.name as position_name
        from coverage_requirements c
        left join positions p on p.id = c.position_id
        where c.location_id=%s::uuid
        order by c.day_of_week, c.start_time
        """,
        (location_id,),
    )


def create_coverage(location_id, form) -> None:
    db.execute(
        """
        insert into coverage_requirements
            (location_id, day_of_week, start_time, end_time, position_id, min_staff, ideal_staff)
        values (%s::uuid, %s, %s, %s, %s::uuid, %s, %s)
        """,
        (location_id, _int(form.get("day_of_week")), _time(form.get("start_time")),
         _time(form.get("end_time")), form.get("position_id"),
         _int(form.get("min_staff"), 1), _int(form.get("ideal_staff"), 1)),
    )


def delete_coverage(coverage_id) -> None:
    db.execute("delete from coverage_requirements where id=%s::uuid", (coverage_id,))
