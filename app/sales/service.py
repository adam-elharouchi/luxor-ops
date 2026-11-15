"""Sales & labor DB adapter: Clover/Sling import and the dashboard aggregates."""
from __future__ import annotations

from collections import defaultdict
from datetime import timedelta

from .. import db
from ..availability.intervals import time_to_min
from . import calc
from .clover import parse_clover_orders
from .sling import parse_sling_csv

DAY_LABELS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
WEEKS = 8  # the seed window; each weekday appears exactly 8 times in 56 days


# ---- imports ---------------------------------------------------------------

def import_clover(location_id, data):
    orders = parse_clover_orders(data)
    imported = 0
    with db.get_conn() as conn:
        with conn.cursor() as cur:
            for o in orders:
                cur.execute(
                    """
                    insert into sales_orders (location_id, clover_order_id, ordered_at, total_cents, employee_clover_id)
                    values (%s::uuid, %s, %s, %s, %s)
                    on conflict (clover_order_id) do nothing returning id
                    """,
                    (location_id, o["clover_order_id"], o["ordered_at"], o["total_cents"], o["employee_clover_id"]))
                row = cur.fetchone()
                if not row:
                    continue
                imported += 1
                for li in o["line_items"]:
                    cur.execute(
                        "insert into sales_line_items (order_id, clover_item_id, name, price_cents, quantity)"
                        " values (%s, %s, %s, %s, %s)",
                        (row["id"], li["clover_item_id"], li["name"], li["price_cents"], li["quantity"]))
    return {"parsed": len(orders), "imported": imported, "skipped": len(orders) - imported}


def import_sling(location_id, text):
    parsed = parse_sling_csv(text)
    emps = db.query("select id, name, email from employees where location_id=%s::uuid", (location_id,))
    by_email = {(e["email"] or "").lower(): e["id"] for e in emps}
    by_name = {(e["name"] or "").lower(): e["id"] for e in emps}
    imported, unmatched = 0, []
    with db.get_conn() as conn:
        with conn.cursor() as cur:
            for r in parsed["rows"]:
                eid = by_email.get(r["employee_email"].lower()) or by_name.get(r["employee_name"].lower())
                if not eid:
                    unmatched.append(r["employee_name"] or r["employee_email"] or "?")
                    continue
                cur.execute(
                    "insert into timesheets (employee_id, clock_in, clock_out, break_minutes, source)"
                    " values (%s, %s, %s, %s, 'sling_csv')",
                    (eid, r["clock_in"], r["clock_out"], r["break_minutes"]))
                imported += 1
    return {"parsed": len(parsed["rows"]), "imported": imported,
            "unmatched": sorted(set(unmatched)), "columns": parsed["columns"]}


# ---- dashboard -------------------------------------------------------------

def _operating_hours(location_id):
    rows = db.query(
        "select open_time, close_time from operating_hours "
        "where location_id=%s::uuid and open_time is not null", (location_id,))
    if not rows:
        return 7, 19
    return min(time_to_min(r["open_time"]) for r in rows) // 60, \
        -(-max(time_to_min(r["close_time"]) for r in rows) // 60)


def dashboard(location_id, orders_per_staff=15):
    orders = db.query(
        "select ordered_at, total_cents from sales_orders where location_id=%s::uuid order by ordered_at",
        (location_id,))
    if not orders:
        return {"empty": True}

    now_ref = max(o["ordered_at"] for o in orders)
    day_start = now_ref.replace(hour=0, minute=0, second=0, microsecond=0)

    def rev(a, b):
        return sum(o["total_cents"] for o in orders if a <= o["ordered_at"] < b) / 100.0

    rev_today = rev(day_start, day_start + timedelta(days=1))
    rev_week = rev(now_ref - timedelta(days=7), now_ref + timedelta(seconds=1))
    rev_prev = rev(now_ref - timedelta(days=14), now_ref - timedelta(days=7))

    cell_orders = defaultdict(int)
    hour_rev = defaultdict(float)
    for o in orders:
        d = o["ordered_at"]
        cell_orders[(d.weekday(), d.hour)] += 1
        hour_rev[d.hour] += o["total_cents"] / 100.0

    # labor from timesheets
    ts = db.query(
        "select t.clock_in, t.clock_out, t.break_minutes, e.hourly_rate "
        "from timesheets t join employees e on e.id = t.employee_id where e.location_id=%s::uuid",
        (location_id,))
    hour_labor = defaultdict(float)
    cell_staff = defaultdict(int)
    for t in ts:
        if not t["clock_out"]:
            continue
        rate = float(t["hourly_rate"])
        total_hours = calc.timesheet_hours(t["clock_in"], t["clock_out"], t["break_minutes"])
        spanned, hh = [], t["clock_in"]
        while hh < t["clock_out"]:
            spanned.append((hh.weekday(), hh.hour))
            hh = hh.replace(minute=0, second=0, microsecond=0) + timedelta(hours=1)
        if not spanned:
            continue
        per_hour_cost = total_hours * rate / len(spanned)
        for (dw, h) in spanned:
            hour_labor[h] += per_hour_cost
            cell_staff[(dw, h)] += 1

    total_rev = sum(o["total_cents"] for o in orders) / 100.0
    total_labor = sum(hour_labor.values())

    oh, ch = _operating_hours(location_id)
    hours_range = list(range(oh, ch))

    labor_by_hour = []
    for h in hours_range:
        r = hour_rev.get(h, 0.0)
        labor_by_hour.append({"hour": h, "revenue": round(r, 0), "labor": round(hour_labor.get(h, 0.0), 0),
                              "labor_pct": calc.pct(hour_labor.get(h, 0.0), r)})

    # heatmap (avg orders per week) + staffing flags per (dow, hour)
    heatmap, staffing = [], []
    max_cell = max((cell_orders.get((d, h), 0) / WEEKS for d in range(7) for h in hours_range), default=1) or 1
    for d in range(7):
        hrow, srow = [], []
        for h in hours_range:
            avg_orders = cell_orders.get((d, h), 0) / WEEKS
            avg_staff = cell_staff.get((d, h), 0) / WEEKS
            hrow.append({"hour": h, "orders": round(avg_orders, 1),
                         "intensity": round(avg_orders / max_cell, 2)})
            srow.append({"hour": h, "orders": round(avg_orders, 1), "staff": round(avg_staff, 1),
                         "flag": calc.staffing_flag(avg_staff, avg_orders, orders_per_staff)})
        heatmap.append({"day": DAY_LABELS[d], "hours": hrow})
        staffing.append({"day": DAY_LABELS[d], "hours": srow})

    top_rev = db.query(
        "select sli.name, sum(sli.quantity*sli.price_cents) as rev, sum(sli.quantity) as qty "
        "from sales_line_items sli join sales_orders so on so.id=sli.order_id "
        "where so.location_id=%s::uuid group by sli.name order by rev desc limit 10", (location_id,))
    top_qty = db.query(
        "select sli.name, sum(sli.quantity) as qty from sales_line_items sli "
        "join sales_orders so on so.id=sli.order_id where so.location_id=%s::uuid "
        "group by sli.name order by qty desc limit 10", (location_id,))

    usage_cost = float(db.query(
        """
        select coalesce(sum(sli.quantity * r.quantity * i.unit_cost), 0) as c
        from sales_line_items sli
        join sales_orders so on so.id = sli.order_id
        join menu_items mi on mi.clover_item_id = sli.clover_item_id
        join recipes r on r.menu_item_id = mi.id
        join ingredients i on i.id = r.ingredient_id
        where so.location_id=%s::uuid
        """, (location_id,))[0]["c"])

    return {
        "empty": False, "now_ref": now_ref,
        "rev_today": round(rev_today, 2), "rev_week": round(rev_week, 2), "rev_prev": round(rev_prev, 2),
        "week_delta_pct": calc.pct(rev_week - rev_prev, rev_prev),
        "labor_pct_overall": calc.pct(total_labor, total_rev),
        "total_labor": round(total_labor, 0), "total_rev": round(total_rev, 0),
        "food_pct": calc.pct(usage_cost, total_rev),
        "labor_by_hour": labor_by_hour, "heatmap": heatmap, "staffing": staffing,
        "hours_range": hours_range, "top_rev": top_rev, "top_qty": top_qty,
        "orders_per_staff": orders_per_staff,
    }


# ---- coverage suggestions from sales ---------------------------------------

def suggest_coverage(location_id, orders_per_staff=15):
    bands = db.query(
        "select c.*, p.name as position_name from coverage_requirements c "
        "left join positions p on p.id=c.position_id where c.location_id=%s::uuid "
        "order by c.day_of_week, c.start_time", (location_id,))
    orders = db.query("select ordered_at from sales_orders where location_id=%s::uuid", (location_id,))
    cnt = defaultdict(int)
    for o in orders:
        cnt[(o["ordered_at"].weekday(), o["ordered_at"].hour)] += 1
    out = []
    for b in bands:
        sh, eh = time_to_min(b["start_time"]) // 60, -(-time_to_min(b["end_time"]) // 60)
        hours = max(1, eh - sh)
        avg_orders_per_hour = sum(cnt.get((b["day_of_week"], h), 0) for h in range(sh, eh)) / WEEKS / hours
        proposed = max(b["min_staff"], int(avg_orders_per_hour / orders_per_staff + 0.6))
        out.append({
            "id": b["id"], "day": DAY_LABELS[b["day_of_week"]],
            "start": b["start_time"].strftime("%H:%M"), "end": b["end_time"].strftime("%H:%M"),
            "position_name": b["position_name"], "current_ideal": b["ideal_staff"],
            "avg_orders_per_hour": round(avg_orders_per_hour, 1), "proposed_ideal": proposed,
        })
    return out


def apply_suggested_coverage(form):
    n = 0
    for key, value in form.items():
        if not key.startswith("ideal_"):
            continue
        band_id = key[len("ideal_"):]
        try:
            ideal = int(value)
        except (TypeError, ValueError):
            continue
        db.execute("update coverage_requirements set ideal_staff=%s where id=%s::uuid", (ideal, band_id))
        n += 1
    return n
