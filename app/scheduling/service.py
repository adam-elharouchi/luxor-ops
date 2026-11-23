"""DB adapter for the scheduling engine: builds engine inputs from the database
(reusing the Phase 2 availability resolver), runs the pure engine, and persists
the resulting draft. Also handles edit/lock/regenerate/publish and view helpers.
"""
from __future__ import annotations

import csv
import io
from datetime import date, datetime, timedelta

from psycopg.types.json import Json

from .. import db
from ..ai import explain as ai_explain
from ..availability import service as avail
from ..availability.intervals import min_to_time, time_to_min
from ..settings import service as settings_service
from . import engine as E

DAY_LABELS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]


def _week_dates(week_start: date):
    return [week_start + timedelta(days=i) for i in range(7)]


# ---- building the engine input ---------------------------------------------

def _history_counts(location_id, week_start: date) -> dict:
    rows = db.query(
        """
        select s.employee_id,
               sum(case when s.is_opener then 1 else 0 end) as opens,
               sum(case when s.is_closer then 1 else 0 end) as closes,
               sum(case when extract(dow from s.start_datetime) in (0, 6) then 1 else 0 end) as weekends
        from shifts s join schedules sc on sc.id = s.schedule_id
        where sc.location_id=%s::uuid and sc.status='published'
          and sc.week_start >= %s and sc.week_start < %s
        group by s.employee_id
        """,
        (location_id, week_start - timedelta(days=28), week_start),
    )
    return {str(r["employee_id"]): r for r in rows}


def build_engine_input(location_id, week_start: date, locked=None) -> E.EngineInput:
    week = _week_dates(week_start)
    hist = _history_counts(location_id, week_start)

    emp_rows = db.query(
        """
        select e.id, e.name, e.max_hours_per_week, e.min_hours_per_week,
               coalesce(q.can_open, false) as can_open, coalesce(q.can_close, false) as can_close
        from employees e left join qualifications q on q.employee_id = e.id
        where e.active and e.role in ('staff', 'manager') and e.location_id=%s::uuid
        order by e.name
        """,
        (location_id,),
    )
    # Positions and availability are loaded for the whole roster in a handful of
    # queries (not per employee per day): one round trip each adds up to more
    # than the web worker's timeout against a remote database.
    emp_ids = [r["id"] for r in emp_rows]
    positions: dict = {}
    if emp_ids:
        for x in db.query(
                "select employee_id, position_id from employee_positions where employee_id = any(%s)",
                (emp_ids,)):
            positions.setdefault(str(x["employee_id"]), []).append(str(x["position_id"]))
    windows_by_emp = avail.resolve_availability_bulk(emp_ids, week)

    employees = []
    for r in emp_rows:
        pos = positions.get(str(r["id"]), [])
        availability = {}
        for dow in range(7):
            windows = windows_by_emp.get(str(r["id"]), {}).get(week[dow])
            if windows:
                availability[dow] = [(time_to_min(s), time_to_min(e), p) for (s, e, p) in windows]
        h = hist.get(str(r["id"]), {})
        employees.append(E.EmployeeInput(
            id=str(r["id"]), name=r["name"],
            max_hours_per_week=float(r["max_hours_per_week"]),
            min_hours_per_week=float(r["min_hours_per_week"]) if r["min_hours_per_week"] is not None else None,
            can_open=r["can_open"], can_close=r["can_close"],
            position_ids=pos, availability=availability,
            hist_opens=int(h.get("opens", 0) or 0),
            hist_closes=int(h.get("closes", 0) or 0),
            hist_weekends=int(h.get("weekends", 0) or 0),
        ))

    # Holidays and one-off hours take over from the weekly hours. Coverage is
    # trimmed to the hours actually open, so a closed day needs nobody.
    hours = settings_service.week_hours(location_id, week_start)
    operating = [
        E.OperatingDay(dow, time_to_min(h["open_time"]), time_to_min(h["close_time"]))
        for dow, h in sorted(hours.items()) if h["open_time"] and h["close_time"]
    ]
    open_by_day = {o.day_of_week: o for o in operating}
    coverage = []
    for c in db.query(
            "select day_of_week, start_time, end_time, position_id, min_staff, ideal_staff "
            "from coverage_requirements where location_id=%s::uuid", (location_id,)):
        o = open_by_day.get(c["day_of_week"])
        if not o:
            continue
        start = max(time_to_min(c["start_time"]), o.open_min)
        end = min(time_to_min(c["end_time"]), o.close_min)
        if end > start:
            coverage.append(E.CoverageReq(c["day_of_week"], start, end,
                                          str(c["position_id"]) if c["position_id"] else None,
                                          c["min_staff"], c["ideal_staff"]))

    sr = settings_service.get_shift_rules(location_id)
    rules = E.ShiftRules(
        min_shift_hours=float(sr["min_shift_hours"]), max_shift_hours=float(sr["max_shift_hours"]),
        slot_minutes=int(sr["slot_minutes"]), max_days_per_week=int(sr["max_days_per_week"]),
        min_rest_hours=float(sr["min_rest_hours_between_shifts"]),
    )
    return E.EngineInput(employees=employees, coverage=coverage, operating=operating,
                         rules=rules, locked=locked or [])


# ---- persistence -----------------------------------------------------------

def _summary(result: E.EngineResult) -> dict:
    return {
        "status": result.status,
        "per_employee": result.fairness.get("per_employee", {}),
        "targets_slots": result.fairness.get("targets_slots", {}),
        "unfilled": [
            {"day_of_week": u.day_of_week, "start_min": u.start_min, "end_min": u.end_min,
             "position_id": u.position_id, "needed": u.needed, "got": u.got, "reason": u.reason}
            for u in result.unfilled
        ],
    }


def _upsert_schedule(location_id, week_start, result) -> str:
    rows = db.execute(
        """
        insert into schedules (location_id, week_start, status, generated_at, solver_status, fairness_summary)
        values (%s::uuid, %s, 'draft', now(), %s, %s)
        on conflict (location_id, week_start) do update set
            status='draft', generated_at=now(),
            solver_status=excluded.solver_status, fairness_summary=excluded.fairness_summary
        returning id
        """,
        (location_id, week_start, result.status, Json(_summary(result))),
    )
    return rows[0]["id"]


def _persist_shifts(schedule_id, week_start, result, keep_locked: bool):
    with db.get_conn() as conn:
        with conn.cursor() as cur:
            if keep_locked:
                cur.execute("delete from shifts where schedule_id=%s and not locked", (schedule_id,))
            else:
                cur.execute("delete from shifts where schedule_id=%s", (schedule_id,))
            for s in result.shifts:
                if keep_locked and s.locked:
                    continue  # already in the table
                day_date = week_start + timedelta(days=s.day_of_week)
                start_dt = datetime.combine(day_date, min_to_time(s.start_min))
                end_dt = datetime.combine(day_date, min_to_time(s.end_min))
                cur.execute(
                    """
                    insert into shifts (schedule_id, employee_id, position_id, start_datetime,
                                        end_datetime, is_opener, is_closer, locked, source)
                    values (%s, %s::uuid, %s::uuid, %s, %s, %s, %s, %s, %s)
                    """,
                    (schedule_id, s.employee_id, s.position_id, start_dt, end_dt,
                     s.is_opener, s.is_closer, s.locked, s.source),
                )


def _explain_and_store(schedule_id, result, week_start) -> None:
    """Generate and store a plain-English explanation (no-op without an API key)."""
    try:
        fairness_rows = list(result.fairness.get("per_employee", {}).values())
        unfilled_rows = [
            {"label": DAY_LABELS[u.day_of_week],
             "start": f"{u.start_min // 60:02d}:{u.start_min % 60:02d}",
             "end": f"{u.end_min // 60:02d}:{u.end_min % 60:02d}",
             "needed": u.needed, "got": u.got, "reason": u.reason}
            for u in result.unfilled
        ]
        text = ai_explain.explain_schedule(
            fairness_rows, unfilled_rows, week_start.strftime("%b %d, %Y"), schedule_id=str(schedule_id))
        if text:
            db.execute("update schedules set ai_explanation=%s where id=%s::uuid", (text, str(schedule_id)))
    except Exception:  # noqa: BLE001 — AI must never break generation
        pass


def explain_now(schedule_id):
    """Manually (re)generate the explanation for an existing schedule."""
    sched = get_schedule_by_id(schedule_id)
    if not sched:
        return None
    text = ai_explain.explain_schedule(
        fairness_rows(sched), unfilled_rows(sched),
        sched["week_start"].strftime("%b %d, %Y"), schedule_id=str(schedule_id))
    if text:
        db.execute("update schedules set ai_explanation=%s where id=%s::uuid", (text, str(schedule_id)))
    return text


def generate(location_id, week_start: date):
    result = E.solve(build_engine_input(location_id, week_start, locked=[]))
    schedule_id = _upsert_schedule(location_id, week_start, result)
    _persist_shifts(schedule_id, week_start, result, keep_locked=False)
    _explain_and_store(schedule_id, result, week_start)
    return schedule_id, result


def regenerate(schedule_id):
    sched = get_schedule_by_id(schedule_id)
    week_start = sched["week_start"]
    locked = []
    for r in db.query("select * from shifts where schedule_id=%s and locked", (schedule_id,)):
        dow = (r["start_datetime"].date() - week_start).days
        locked.append(E.LockedShift(
            employee_id=str(r["employee_id"]),
            position_id=str(r["position_id"]) if r["position_id"] else None,
            day_of_week=dow,
            start_min=r["start_datetime"].hour * 60 + r["start_datetime"].minute,
            end_min=r["end_datetime"].hour * 60 + r["end_datetime"].minute,
            is_opener=r["is_opener"], is_closer=r["is_closer"],
        ))
    result = E.solve(build_engine_input(sched["location_id"], week_start, locked=locked))
    db.execute(
        "update schedules set generated_at=now(), solver_status=%s, fairness_summary=%s, status='draft' where id=%s",
        (result.status, Json(_summary(result)), schedule_id),
    )
    _persist_shifts(schedule_id, week_start, result, keep_locked=True)
    _explain_and_store(schedule_id, result, week_start)
    return result


def publish(schedule_id):
    db.execute("update schedules set status='published' where id=%s", (schedule_id,))


# ---- reads -----------------------------------------------------------------

def get_schedule(location_id, week_start):
    rows = db.query("select * from schedules where location_id=%s::uuid and week_start=%s",
                    (location_id, week_start))
    return rows[0] if rows else None


def get_schedule_by_id(schedule_id):
    rows = db.query("select * from schedules where id=%s::uuid", (schedule_id,))
    return rows[0] if rows else None


def list_shifts(schedule_id):
    return db.query(
        """
        select sh.id, sh.employee_id, sh.position_id, sh.start_datetime, sh.end_datetime,
               sh.is_opener, sh.is_closer, sh.locked, sh.source,
               e.name as employee_name, p.name as position_name
        from shifts sh
        join employees e on e.id = sh.employee_id
        left join positions p on p.id = sh.position_id
        where sh.schedule_id=%s::uuid
        order by sh.start_datetime, e.name
        """,
        (schedule_id,),
    )


def schedulable_employees(location_id):
    return db.query(
        "select id, name from employees where active and role in ('staff', 'manager') and location_id=%s::uuid order by name",
        (location_id,),
    )


def staff_published_shifts(employee_id, week_start):
    return db.query(
        """
        select sh.id, sh.employee_id, sh.start_datetime, sh.end_datetime, sh.is_opener, sh.is_closer,
               p.name as position_name
        from shifts sh
        join schedules sc on sc.id = sh.schedule_id
        left join positions p on p.id = sh.position_id
        where sc.week_start=%s and sc.status='published' and sh.employee_id=%s::uuid
        order by sh.start_datetime
        """,
        (week_start, employee_id),
    )


def coverage_view(location_id, schedule_id):
    """Per-day hourly strip: required (min/ideal) vs scheduled, with a colour."""
    sched = get_schedule_by_id(schedule_id)
    op = {dow: h for dow, h in settings_service.week_hours(location_id, sched["week_start"]).items()
          if h["open_time"] and h["close_time"]}
    reqs = db.query("select day_of_week, start_time, end_time, min_staff, ideal_staff "
                    "from coverage_requirements where location_id=%s::uuid", (location_id,))
    shifts = list_shifts(schedule_id)

    out = []
    for dow in sorted(op):
        o = op[dow]
        oh, ch = time_to_min(o["open_time"]) // 60, time_to_min(o["close_time"]) // 60
        hours = []
        for h in range(oh, ch):
            hm = h * 60
            req_min = sum(r["min_staff"] for r in reqs
                          if r["day_of_week"] == dow and time_to_min(r["start_time"]) <= hm < time_to_min(r["end_time"]))
            req_ideal = sum(r["ideal_staff"] for r in reqs
                            if r["day_of_week"] == dow and time_to_min(r["start_time"]) <= hm < time_to_min(r["end_time"]))
            filled = sum(1 for s in shifts
                         if s["start_datetime"].weekday() == dow
                         and s["start_datetime"].hour <= h < s["end_datetime"].hour)
            if req_min and filled < req_min:
                color = "red"
            elif req_ideal and filled < req_ideal:
                color = "amber"
            else:
                color = "green"
            hours.append({"hour": h, "filled": filled, "req_min": req_min,
                          "req_ideal": req_ideal, "color": color})
        out.append({"day_of_week": dow, "label": DAY_LABELS[dow], "hours": hours})
    return out


def unfilled_rows(schedule):
    summary = schedule.get("fairness_summary") or {}
    rows = []
    for u in summary.get("unfilled", []):
        rows.append({
            "label": DAY_LABELS[u["day_of_week"]],
            "start": f"{u['start_min'] // 60:02d}:{u['start_min'] % 60:02d}",
            "end": f"{u['end_min'] // 60:02d}:{u['end_min'] % 60:02d}",
            "needed": u["needed"], "got": u["got"], "reason": u["reason"],
        })
    return rows


def fairness_rows(schedule):
    summary = schedule.get("fairness_summary") or {}
    return sorted(summary.get("per_employee", {}).values(), key=lambda r: r["name"])


# ---- edits (each makes the shift locked/manual) ----------------------------

def _op_bounds(location_id, dow, week_start):
    h = settings_service.week_hours(location_id, week_start).get(dow)
    if not h or h["open_time"] is None:
        return None, None
    return time_to_min(h["open_time"]), time_to_min(h["close_time"])


def add_shift(schedule_id, location_id, week_start, employee_id, position_id, dow, start_min, end_min):
    open_min, close_min = _op_bounds(location_id, dow, week_start)
    day_date = week_start + timedelta(days=dow)
    start_dt = datetime.combine(day_date, min_to_time(start_min))
    end_dt = datetime.combine(day_date, min_to_time(end_min))
    db.execute(
        """
        insert into shifts (schedule_id, employee_id, position_id, start_datetime, end_datetime,
                            is_opener, is_closer, locked, source)
        values (%s::uuid, %s::uuid, %s::uuid, %s, %s, %s, %s, true, 'manual')
        """,
        (schedule_id, employee_id, position_id or None, start_dt, end_dt,
         open_min is not None and start_min == open_min, close_min is not None and end_min == close_min),
    )


def delete_shift(shift_id):
    db.execute("delete from shifts where id=%s::uuid", (shift_id,))


def toggle_lock(shift_id):
    db.execute("update shifts set locked = not locked where id=%s::uuid", (shift_id,))


def schedule_csv(schedule_id) -> str:
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["Day", "Date", "Employee", "Position", "Start", "End", "Opener", "Closer"])
    for s in list_shifts(schedule_id):
        sd = s["start_datetime"]
        w.writerow([DAY_LABELS[sd.weekday()], sd.strftime("%Y-%m-%d"), s["employee_name"],
                    s["position_name"] or "", sd.strftime("%H:%M"), s["end_datetime"].strftime("%H:%M"),
                    "yes" if s["is_opener"] else "", "yes" if s["is_closer"] else ""])
    return buf.getvalue()
