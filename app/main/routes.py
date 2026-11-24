from __future__ import annotations

from flask import current_app, jsonify, render_template, send_from_directory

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


@bp.route("/manifest.webmanifest")
def manifest():
    """Lets phones install Luxor Ops to the home screen (public)."""
    data = {
        "name": "Luxor Ops", "short_name": "Luxor Ops",
        "description": "Schedules, availability and inventory for Luxor Cafe.",
        "start_url": "/", "scope": "/", "display": "standalone",
        "background_color": "#0D0D0D", "theme_color": "#0D0D0D",
        "icons": [
            {"src": "/static/icons/icon-192.png", "sizes": "192x192", "type": "image/png"},
            {"src": "/static/icons/icon-512.png", "sizes": "512x512", "type": "image/png"},
            {"src": "/static/icons/icon-maskable-512.png", "sizes": "512x512", "type": "image/png",
             "purpose": "maskable"},
        ],
    }
    resp = jsonify(data)
    resp.mimetype = "application/manifest+json"
    return resp


@bp.route("/sw.js")
def service_worker():
    """Served from the site root so it can look after every page (public)."""
    resp = send_from_directory(current_app.static_folder, "sw.js", mimetype="application/javascript", max_age=0)
    resp.headers["Cache-Control"] = "no-cache"
    return resp


@bp.route("/push/key")
@login_required
def push_key():
    from .. import push
    return jsonify(key=push.public_key())


@bp.route("/push/subscribe", methods=["POST"])
@login_required
def push_subscribe():
    from flask import request
    from .. import push
    ok = push.subscribe(current_user()["employee_id"], request.get_json(silent=True) or {},
                        request.headers.get("User-Agent", ""))
    return (jsonify(ok=True), 200) if ok else (jsonify(error="That subscription wasn't valid."), 400)


@bp.route("/push/unsubscribe", methods=["POST"])
@login_required
def push_unsubscribe():
    from flask import request
    from .. import push
    push.unsubscribe((request.get_json(silent=True) or {}).get("endpoint", ""))
    return jsonify(ok=True)


@bp.route("/push/test", methods=["POST"])
@login_required
def push_test():
    from .. import push
    n = push.send(current_user()["employee_id"], "Luxor Ops alerts are on",
                  "You'll get a message here for new schedules, shift swaps and reminders.", "/")
    return jsonify(sent=n)


@bp.route("/offline")
def offline():
    return render_template("offline.html")


def _one(sql, params=()):
    rows = db.query(sql, params)
    return rows[0] if rows else {}


def _owner_metrics(loc):
    staff = _one("select count(*) as n from employees where active and role in ('staff', 'manager') and location_id=%s::uuid", (loc,)).get("n", 0)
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
    from datetime import date
    user = current_user()
    if user["role"] in ("owner", "admin", "manager"):
        from ..availability import service as av
        from ..scheduling import offers
        loc = people.default_location_id()
        m = _owner_metrics(loc)
        m.update(
            swaps=len(offers.offers_for_review()["waiting"]),
            time_off=len(av.list_pending_time_off(loc)),
            missing_avail=len({str(r["id"]) for r in db.query(
                "select id from employees where active and role in ('staff', 'manager') and location_id=%s::uuid",
                (loc,))} - av.submitted_ids(next_monday())),
            today=date.today(),
        )
        return render_template("index.html", m=m)
    profile = people.get_employee(user["employee_id"]) or {}
    profile = {k: v for k, v in profile.items() if k != "hourly_rate"}  # pay is owner-only
    return render_template("index.html", profile=profile or None, today=date.today())
