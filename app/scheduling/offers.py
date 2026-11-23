"""Shift changes with reasons, and shift offers.

Every change to a published schedule records why, and who made it, so staff
see what happened to their shift and Abdel can look back later.

A shift offer: someone who can't work a shift offers it to everyone who can
work it, or to one named coworker. Someone takes it. The owner or a manager
approves, and only then does the shift move to the new person.
"""
from __future__ import annotations

from typing import Optional

from .. import db

DAY = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]


# ---- change log -----------------------------------------------------------------

def summary(shift: dict) -> str:
    s, e = shift["start_datetime"], shift["end_datetime"]
    text = f"{DAY[s.weekday()]} {s.strftime('%b')} {s.day}, {s.strftime('%-H:%M')}–{e.strftime('%-H:%M')}"
    if shift.get("position_name"):
        text += f" · {shift['position_name']}"
    return text


def log_change(schedule_id, employee_id, changed_by, action: str, shift_summary: str, reason: str) -> None:
    db.execute(
        "insert into shift_changes (schedule_id, employee_id, changed_by, action, shift_summary, reason) "
        "values (%s::uuid, %s::uuid, %s::uuid, %s, %s, %s)",
        (str(schedule_id), str(employee_id) if employee_id else None,
         str(changed_by) if changed_by else None, action, shift_summary, reason.strip()[:300]))


def changes_for_schedule(schedule_id) -> list:
    return db.query(
        """
        select c.*, e.name as employee_name, b.name as changed_by_name
        from shift_changes c
        left join employees e on e.id = c.employee_id
        left join employees b on b.id = c.changed_by
        where c.schedule_id = %s::uuid order by c.created_at desc
        """, (str(schedule_id),))


def changes_for_employee(employee_id, week_start) -> list:
    return db.query(
        """
        select c.*, b.name as changed_by_name
        from shift_changes c
        join schedules sc on sc.id = c.schedule_id
        left join employees b on b.id = c.changed_by
        where c.employee_id = %s::uuid and sc.week_start = %s
        order by c.created_at desc
        """, (str(employee_id), week_start))


def get_shift(shift_id) -> Optional[dict]:
    rows = db.query(
        """
        select sh.*, p.name as position_name, e.name as employee_name, sc.status as schedule_status,
               sc.week_start
        from shifts sh
        join schedules sc on sc.id = sh.schedule_id
        join employees e on e.id = sh.employee_id
        left join positions p on p.id = sh.position_id
        where sh.id = %s::uuid
        """, (str(shift_id),))
    return rows[0] if rows else None


# ---- who can take a shift ------------------------------------------------------

def can_take(employee_id, shift: dict) -> Optional[str]:
    """None if this person can work the shift, else the reason they can't."""
    if str(employee_id) == str(shift["employee_id"]):
        return "It's already your shift."
    emp = db.query("select e.active, e.role, coalesce(q.can_open, false) as can_open, "
                   "coalesce(q.can_close, false) as can_close from employees e "
                   "left join qualifications q on q.employee_id = e.id where e.id = %s::uuid", (str(employee_id),))
    if not emp or not emp[0]["active"] or emp[0]["role"] not in ("staff", "manager"):
        return "Only people on the schedule can take shifts."
    emp = emp[0]
    if shift.get("position_id"):
        has = db.query("select 1 from employee_positions where employee_id=%s::uuid and position_id=%s::uuid",
                       (str(employee_id), str(shift["position_id"])))
        if not has:
            return f"This shift needs someone trained for {shift.get('position_name') or 'that position'}."
    if shift.get("is_opener") and not emp["can_open"]:
        return "This shift opens the cafe, and you're not set up to open."
    if shift.get("is_closer") and not emp["can_close"]:
        return "This shift closes the cafe, and you're not set up to close."
    clash = db.query(
        "select 1 from shifts where employee_id=%s::uuid and id <> %s::uuid "
        "and start_datetime < %s and end_datetime > %s",
        (str(employee_id), str(shift["id"]), shift["end_datetime"], shift["start_datetime"]))
    if clash:
        return "You already have a shift at that time."
    return None


def coworkers_for(shift: dict) -> list:
    """People who could take this shift, for the 'offer to someone' list."""
    rows = db.query("select id, name from employees where active and role in ('staff', 'manager') "
                    "and id <> %s::uuid order by name", (str(shift["employee_id"]),))
    return [r for r in rows if can_take(r["id"], shift) is None]


# ---- offers ---------------------------------------------------------------------

_OFFER_SELECT = """
    select o.*, sh.start_datetime, sh.end_datetime, sh.employee_id as shift_owner, sh.position_id,
           sh.is_opener, sh.is_closer, p.name as position_name,
           ob.name as offered_by_name, ot.name as offered_to_name, tb.name as taken_by_name
    from shift_offers o
    join shifts sh on sh.id = o.shift_id
    left join positions p on p.id = sh.position_id
    join employees ob on ob.id = o.offered_by
    left join employees ot on ot.id = o.offered_to
    left join employees tb on tb.id = o.taken_by
"""


def get_offer(offer_id) -> Optional[dict]:
    rows = db.query(_OFFER_SELECT + " where o.id = %s::uuid", (str(offer_id),))
    return rows[0] if rows else None


def live_offer_for_shift(shift_id) -> Optional[dict]:
    rows = db.query(_OFFER_SELECT + " where o.shift_id = %s::uuid and o.status in ('open', 'taken')",
                    (str(shift_id),))
    return rows[0] if rows else None


def create_offer(shift: dict, offered_by, offered_to=None, note: str = "") -> str:
    rows = db.execute(
        "insert into shift_offers (shift_id, offered_by, offered_to, note) "
        "values (%s::uuid, %s::uuid, %s::uuid, %s) returning id",
        (str(shift["id"]), str(offered_by), str(offered_to) if offered_to else None,
         (note or "").strip()[:300] or None))
    return rows[0]["id"]


def offers_made_by(employee_id) -> list:
    return db.query(_OFFER_SELECT + " where o.offered_by = %s::uuid and sh.end_datetime > now() "
                    "order by sh.start_datetime", (str(employee_id),))


def offers_open_to(employee_id) -> list:
    """Open offers this person could take: to anyone, or to them by name."""
    rows = db.query(_OFFER_SELECT + " where o.status = 'open' and o.offered_by <> %s::uuid "
                    "and (o.offered_to is null or o.offered_to = %s::uuid) and sh.start_datetime > now() "
                    "order by sh.start_datetime", (str(employee_id), str(employee_id)))
    out = []
    for o in rows:
        shift = {"id": o["shift_id"], "employee_id": o["shift_owner"], "position_id": o["position_id"],
                 "position_name": o["position_name"], "is_opener": o["is_opener"], "is_closer": o["is_closer"],
                 "start_datetime": o["start_datetime"], "end_datetime": o["end_datetime"]}
        if can_take(employee_id, shift) is None:
            out.append(o)
    return out


def offers_for_review() -> dict:
    """For the owner and managers: taken offers waiting for approval, and open ones."""
    rows = db.query(_OFFER_SELECT + " where o.status in ('open', 'taken') and sh.end_datetime > now() "
                    "order by o.status desc, sh.start_datetime")
    recent = db.query(_OFFER_SELECT + " where o.status in ('approved', 'declined') "
                      "order by o.decided_at desc limit 10")
    return {"waiting": [r for r in rows if r["status"] == "taken"],
            "open": [r for r in rows if r["status"] == "open"], "recent": recent}


def take(offer_id, employee_id) -> bool:
    rows = db.execute("update shift_offers set status='taken', taken_by=%s::uuid "
                      "where id=%s::uuid and status='open' returning id", (str(employee_id), str(offer_id)))
    return bool(rows)


def cancel(offer_id, employee_id) -> bool:
    rows = db.execute("update shift_offers set status='cancelled' where id=%s::uuid "
                      "and offered_by=%s::uuid and status in ('open', 'taken') returning id",
                      (str(offer_id), str(employee_id)))
    return bool(rows)


def decline(offer_id, decided_by) -> bool:
    rows = db.execute("update shift_offers set status='declined', decided_by=%s::uuid, decided_at=now() "
                      "where id=%s::uuid and status='taken' returning id", (str(decided_by), str(offer_id)))
    return bool(rows)


def approve(offer_id, decided_by) -> Optional[str]:
    """Move the shift to the person who took it. Returns an error message, or None."""
    offer = get_offer(offer_id)
    if not offer or offer["status"] != "taken":
        return "That offer isn't waiting for approval any more."
    shift = get_shift(offer["shift_id"])
    if not shift:
        return "That shift no longer exists."
    problem = can_take(offer["taken_by"], shift)
    if problem:
        return f"{offer['taken_by_name']} can't take it any more: {problem}"
    with db.get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("update shift_offers set status='approved', decided_by=%s::uuid, decided_at=now() "
                        "where id=%s::uuid and status='taken'", (str(decided_by), str(offer_id)))
            if cur.rowcount != 1:
                return "That offer isn't waiting for approval any more."
            cur.execute("update shifts set employee_id=%s::uuid, locked=true, source='manual' where id=%s::uuid",
                        (str(offer["taken_by"]), str(offer["shift_id"])))
    reason = f"{offer['offered_by_name']} couldn't work it; {offer['taken_by_name']} took it (shift offer)."
    if offer.get("note"):
        reason += f" Note: {offer['note']}"
    text = summary(shift)
    log_change(shift["schedule_id"], offer["offered_by"], decided_by, "reassigned", text, reason)
    log_change(shift["schedule_id"], offer["taken_by"], decided_by, "added", text, reason)
    return None
