"""Queries for employees, positions, and qualifications.

uuid columns are compared/inserted with an explicit ::uuid cast so that string
ids coming from URLs/forms work (psycopg 3 sends Python str as text, which does
not implicitly compare against uuid).
"""
from __future__ import annotations

from typing import Optional

from .. import db


def default_location_id() -> Optional[str]:
    rows = db.query("select id from locations order by created_at, name limit 1")
    return rows[0]["id"] if rows else None


def list_employees() -> list:
    return db.query(
        """
        select e.id, e.name, e.email, e.role, e.hourly_rate, e.active,
               e.max_hours_per_week, e.min_hours_per_week,
               coalesce(q.can_open, false)  as can_open,
               coalesce(q.can_close, false) as can_close,
               coalesce(array_remove(array_agg(p.name order by p.name), null), '{}') as positions
        from employees e
        left join qualifications q   on q.employee_id = e.id
        left join employee_positions ep on ep.employee_id = e.id
        left join positions p        on p.id = ep.position_id
        group by e.id, q.can_open, q.can_close
        order by e.role desc, e.active desc, e.name
        """
    )


def get_employee(employee_id: str) -> Optional[dict]:
    rows = db.query("select * from employees where id = %s::uuid", (employee_id,))
    if not rows:
        return None
    emp = rows[0]
    emp["position_ids"] = [
        r["position_id"]
        for r in db.query(
            "select position_id from employee_positions where employee_id = %s::uuid",
            (employee_id,),
        )
    ]
    emp["positions"] = [
        r["name"]
        for r in db.query(
            """
            select p.name from employee_positions ep
            join positions p on p.id = ep.position_id
            where ep.employee_id = %s::uuid order by p.name
            """,
            (employee_id,),
        )
    ]
    quals = db.query(
        "select can_open, can_close from qualifications where employee_id = %s::uuid",
        (employee_id,),
    )
    emp["can_open"] = quals[0]["can_open"] if quals else False
    emp["can_close"] = quals[0]["can_close"] if quals else False
    return emp


def create_employee(location_id, name, email, role, hourly_rate, max_hours, min_hours) -> str:
    rows = db.execute(
        """
        insert into employees
            (location_id, name, email, role, hourly_rate, max_hours_per_week, min_hours_per_week)
        values (%s, %s, %s, %s, %s, %s, %s)
        returning id
        """,
        (location_id, name, email, role, hourly_rate, max_hours, min_hours),
    )
    return rows[0]["id"]


def update_employee(employee_id, name, email, role, hourly_rate, max_hours, min_hours) -> None:
    db.execute(
        """
        update employees set
            name=%s, email=%s, role=%s, hourly_rate=%s,
            max_hours_per_week=%s, min_hours_per_week=%s
        where id=%s::uuid
        """,
        (name, email, role, hourly_rate, max_hours, min_hours, employee_id),
    )


def set_active(employee_id, active: bool) -> None:
    db.execute("update employees set active=%s where id=%s::uuid", (active, employee_id))


def set_positions(employee_id, position_ids: list) -> None:
    db.execute("delete from employee_positions where employee_id=%s::uuid", (employee_id,))
    for pid in position_ids:
        db.execute(
            """
            insert into employee_positions (employee_id, position_id)
            values (%s::uuid, %s::uuid) on conflict do nothing
            """,
            (employee_id, pid),
        )


def set_qualifications(employee_id, can_open: bool, can_close: bool) -> None:
    db.execute(
        """
        insert into qualifications (employee_id, can_open, can_close)
        values (%s::uuid, %s, %s)
        on conflict (employee_id) do update set
            can_open  = excluded.can_open,
            can_close = excluded.can_close
        """,
        (employee_id, can_open, can_close),
    )


def list_positions() -> list:
    return db.query(
        """
        select p.id, p.name, count(ep.employee_id) as staff_count
        from positions p
        left join employee_positions ep on ep.position_id = p.id
        group by p.id
        order by p.name
        """
    )


def create_position(location_id, name) -> None:
    db.execute(
        """
        insert into positions (location_id, name) values (%s, %s)
        on conflict (location_id, name) do nothing
        """,
        (location_id, name),
    )


def delete_position(position_id) -> None:
    db.execute("delete from positions where id=%s::uuid", (position_id,))


def count_active_employees() -> int:
    return db.query("select count(*) as n from employees where active")[0]["n"]


def delete_employee(employee_id) -> None:
    """Remove a person and everything that belongs only to them (shifts,
    availability, time off, timesheets, sign-in links). Counts and deliveries
    they recorded stay, with no name attached."""
    db.execute("delete from employees where id=%s::uuid", (employee_id,))


def active_owner_count() -> int:
    return db.query("select count(*) as n from employees where role='owner' and active")[0]["n"]


# ---- pay (owner and admin only) ----------------------------------------------

def _week_shift_hours(location_id, week_start):
    """{employee_id: hours} from that week's schedule, and which schedule it was."""
    sched = db.query("select id, status from schedules where location_id=%s::uuid and week_start=%s",
                     (location_id, week_start))
    if not sched:
        return {}, None
    rows = db.query(
        "select employee_id, sum(extract(epoch from (end_datetime - start_datetime)) / 3600.0) as hours, "
        "count(*) as shifts from shifts where schedule_id=%s::uuid group by employee_id", (sched[0]["id"],))
    return {str(r["employee_id"]): (float(r["hours"]), int(r["shifts"])) for r in rows}, sched[0]["status"]


def pay_for_week(location_id, week_start) -> dict:
    """Hours x rate for everyone on that week's schedule."""
    hours, status = _week_shift_hours(location_id, week_start)
    rows = []
    if hours:
        emps = db.query("select id, name, role, hourly_rate from employees where id = any(%s::uuid[]) order by name",
                        (list(hours.keys()),))
        for e in emps:
            h, n = hours[str(e["id"])]
            rate = float(e["hourly_rate"] or 0)
            rows.append({"id": e["id"], "name": e["name"], "role": e["role"], "shifts": n,
                         "hours": round(h, 2), "rate": rate, "pay": round(h * rate, 2)})
    return {"rows": rows, "status": status, "total_hours": round(sum(r["hours"] for r in rows), 2),
            "total_pay": round(sum(r["pay"] for r in rows), 2),
            "missing_rate": [r["name"] for r in rows if not r["rate"]]}


def weekly_pay_totals(location_id, last_week_start, weeks: int = 6) -> list:
    """Hours and pay per week for the last few weeks, in one query."""
    from datetime import timedelta
    first = last_week_start - timedelta(days=7 * (weeks - 1))
    rows = db.query(
        """
        select sc.week_start, sc.status,
               coalesce(sum(extract(epoch from (sh.end_datetime - sh.start_datetime)) / 3600.0), 0) as hours,
               coalesce(sum(extract(epoch from (sh.end_datetime - sh.start_datetime)) / 3600.0
                            * coalesce(e.hourly_rate, 0)), 0) as pay
        from schedules sc
        left join shifts sh on sh.schedule_id = sc.id
        left join employees e on e.id = sh.employee_id
        where sc.location_id = %s::uuid and sc.week_start between %s and %s
        group by sc.week_start, sc.status
        """, (location_id, first, last_week_start))
    by_week = {r["week_start"]: r for r in rows}
    out = []
    for i in range(weeks - 1, -1, -1):
        wk = last_week_start - timedelta(days=7 * i)
        r = by_week.get(wk)
        out.append({"week": wk, "hours": round(float(r["hours"]), 2) if r else 0,
                    "pay": round(float(r["pay"]), 2) if r else 0, "status": r["status"] if r else None})
    return out
