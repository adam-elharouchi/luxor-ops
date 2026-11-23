"""Owner settings data access: operating hours, shift rules, coverage
requirements, and app settings (semester dates + submission deadline).

Save functions accept the posted form (a MultiDict) and parse it here.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta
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


# ---- holidays and one-off hours ----------------------------------------------

def list_special_days(location_id, from_day: Optional[date] = None) -> list:
    return db.query(
        "select id, day, open_time, close_time, note from special_days "
        "where location_id=%s::uuid and day >= %s order by day",
        (location_id, from_day or date.today()))


def save_special_day(location_id, form) -> Optional[str]:
    """Add or replace one date's hours. Returns an error message, or None."""
    day = _date(form.get("day"))
    if not day:
        return "Pick a date."
    closed = form.get("closed") == "on"
    open_t = None if closed else _time(form.get("open"))
    close_t = None if closed else _time(form.get("close"))
    if not closed and (not open_t or not close_t or close_t <= open_t):
        return "Give an opening and closing time, or tick Closed."
    db.execute(
        """
        insert into special_days (location_id, day, open_time, close_time, note)
        values (%s::uuid, %s, %s, %s, %s)
        on conflict (location_id, day) do update set
            open_time=excluded.open_time, close_time=excluded.close_time, note=excluded.note
        """,
        (location_id, day, open_t, close_t, (form.get("note") or "").strip()[:80] or None))
    return None


def delete_special_day(special_day_id) -> None:
    db.execute("delete from special_days where id=%s::uuid", (special_day_id,))


def week_hours(location_id, week_start: date) -> dict:
    """The hours that apply to each day (0=Mon) of one week: the weekly hours,
    with any holiday or one-off hours for that date taking over.
    Each day maps to {"open_time", "close_time", "note", "special"}; a closed
    day has open_time None."""
    out = {h["day_of_week"]: {"open_time": h["open_time"], "close_time": h["close_time"],
                              "note": None, "special": False}
           for h in get_operating_hours(location_id)}
    for s in db.query(
            "select day, open_time, close_time, note from special_days "
            "where location_id=%s::uuid and day >= %s and day < %s",
            (location_id, week_start, week_start + timedelta(days=7))):
        out[(s["day"] - week_start).days] = {"open_time": s["open_time"], "close_time": s["close_time"],
                                            "note": s["note"], "special": True}
    return out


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


KITCHEN_WORDS = ("kitchen", "cook", "prep", "line")
CAFE_WORDS = ("barista", "cafe", "café", "front", "counter", "cashier", "foh")


def coverage_areas(positions) -> list:
    """The choices for "who is this for": Cafe only, Kitchen only, Both, then any
    other position on its own. Each choice is (value, label, [position ids])."""
    kitchen, cafe, other = [], [], []
    for p in positions:
        name = (p["name"] or "").lower()
        if any(w in name for w in KITCHEN_WORDS):
            kitchen.append(p)
        elif any(w in name for w in CAFE_WORDS):
            cafe.append(p)
        else:
            other.append(p)
    ids = lambda ps: [str(p["id"]) for p in ps]
    names = lambda ps: ", ".join(p["name"] for p in ps)
    out = []
    if cafe:
        out.append(("cafe", f"Cafe only ({names(cafe)})", ids(cafe)))
    if kitchen:
        out.append(("kitchen", f"Kitchen only ({names(kitchen)})", ids(kitchen)))
    if cafe and kitchen:
        out.append(("both", "Both cafe and kitchen", ids(cafe) + ids(kitchen)))
    for p in other:
        out.append((f"pos:{p['id']}", p["name"], [str(p["id"])]))
    return out


def create_coverage(location_id, form, positions) -> str:
    """Add the same rule for every day ticked and every position in the chosen
    area. Returns a message for the owner."""
    days = sorted({d for d in (_int(x) for x in form.getlist("days")) if d is not None and 0 <= d <= 6})
    if not days and form.get("day_of_week") not in (None, ""):
        days = [_int(form.get("day_of_week"))]
    if not days:
        raise ValueError("Tick at least one day.")
    start, end = _time(form.get("start_time")), _time(form.get("end_time"))
    if not start or not end or end <= start:
        raise ValueError("The end time has to be after the start time.")
    area = form.get("area")
    if area:
        match = [a for a in coverage_areas(positions) if a[0] == area]
        if not match:
            raise ValueError("Pick who this is for.")
        position_ids = match[0][2]
    elif form.get("position_id"):
        position_ids = [form.get("position_id")]
    else:
        raise ValueError("Pick who this is for.")
    mn = max(0, _int(form.get("min_staff"), 1))
    ideal = max(mn, _int(form.get("ideal_staff"), mn))
    with db.get_conn() as conn:
        with conn.cursor() as cur:
            for d in days:
                for pid in position_ids:
                    cur.execute(
                        """
                        insert into coverage_requirements
                            (location_id, day_of_week, start_time, end_time, position_id, min_staff, ideal_staff)
                        values (%s::uuid, %s, %s, %s, %s::uuid, %s, %s)
                        """,
                        (location_id, d, start, end, pid, mn, ideal))
    n = len(days) * len(position_ids)
    return f"Added {n} coverage rule{'s' if n != 1 else ''} ({len(days)} day{'s' if len(days) != 1 else ''})."


def delete_coverage(coverage_id) -> None:
    db.execute("delete from coverage_requirements where id=%s::uuid", (coverage_id,))
