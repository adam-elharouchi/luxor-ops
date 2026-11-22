from __future__ import annotations

from flask import jsonify, render_template

from . import bp
from .. import db
from ..auth.decorators import login_required
from ..auth.session import current_user
from ..availability.service import next_monday
from ..people import service as people


@bp.route("/healthz")
def healthz():
    """Liveness/readiness probe (public)."""
    return jsonify({"status": "ok", "db": db.ping()})


def _one(sql, params=()):
    rows = db.query(sql, params)
    return rows[0] if rows else {}


def _owner_metrics(loc):
    staff = _one("select count(*) as n from employees where active and role='staff' and location_id=%s::uuid", (loc,)).get("n", 0)
    positions = _one("select count(*) as n from positions where location_id=%s::uuid", (loc,)).get("n", 0)
    reorder = _one(
        "select count(*) as n from ingredients i "
        "join lateral (select counted_qty from stock_counts sc where sc.ingredient_id=i.id order by counted_at desc limit 1) c on true "
        "where i.location_id=%s::uuid and c.counted_qty <= i.reorder_point", (loc,)).get("n", 0)
    sched = db.query("select fairness_summary, status from schedules where location_id=%s::uuid and week_start=%s",
                     (loc, next_monday()))
    gaps = len((sched[0]["fairness_summary"] or {}).get("unfilled", [])) if sched else None
    return {
        "staff": staff, "positions": positions, "reorder": reorder, "gaps": gaps, "has_schedule": bool(sched),
    }


@bp.route("/")
@login_required
def index():
    user = current_user()
    if user["role"] in ("owner", "admin"):
        return render_template("index.html", m=_owner_metrics(people.default_location_id()))
    profile = people.get_employee(user["employee_id"]) or {}
    profile = {k: v for k, v in profile.items() if k != "hourly_rate"}  # pay is owner-only
    return render_template("index.html", profile=profile or None)
