from __future__ import annotations

import json
from datetime import date, datetime

from flask import flash, redirect, render_template, request, url_for

from . import bp, service as av
from .intervals import compress_slots, time_to_min
from ..ai import client as ai_client, parse as ai_parse
from ..auth.decorators import login_required, owner_required
from ..auth.session import current_user
from ..people.service import default_location_id
from ..settings import service as st

DAY_LABELS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]


def _parse_dt(s: str):
    s = (s or "").strip()
    for fmt in ("%Y-%m-%dT%H:%M", "%Y-%m-%dT%H:%M:%S"):
        try:
            return datetime.strptime(s, fmt)
        except ValueError:
            continue
    return None


def _grid_context(loc, employee_id, ref: date):
    geo = av.grid_geometry(loc)
    slots = []
    for i in range(geo["n_slots"]):
        m = geo["start_min"] + i * geo["slot_minutes"]
        slots.append({"i": i, "label": f"{m // 60:02d}:{m % 60:02d}", "is_hour": m % 60 == 0})
    painted: dict = {}
    for b in av.current_blocks(employee_id, ref):
        bs, be = time_to_min(b["start_time"]), time_to_min(b["end_time"])
        for i in range(geo["n_slots"]):
            s = geo["start_min"] + i * geo["slot_minutes"]
            if s >= bs and s + geo["slot_minutes"] <= be:
                painted.setdefault(b["day_of_week"], {})[i] = b["preference"]
    return geo, slots, painted


# ---- staff: availability ---------------------------------------------------

@bp.route("/my/availability")
@login_required
def my_availability():
    user = current_user()
    loc = default_location_id()
    ref = av.next_monday()
    geo, slots, painted = _grid_context(loc, user["employee_id"], ref)
    return render_template(
        "availability/availability.html",
        slots=slots, painted=painted, day_labels=DAY_LABELS,
        ref_date=ref.isoformat(), app_settings=st.get_app_settings(loc),
    )


@bp.route("/my/availability", methods=["POST"])
@login_required
def submit_availability():
    user = current_user()
    loc = default_location_id()

    period_type = request.form.get("period_type", "weekly")
    if period_type not in ("weekly", "monthly", "semester"):
        period_type = "weekly"
    try:
        ref = date.fromisoformat(request.form.get("ref_date", ""))
    except ValueError:
        ref = av.next_monday()

    eff_from, eff_to = av.period_range(period_type, ref, st.get_app_settings(loc))
    geo = av.grid_geometry(loc)
    try:
        grid = json.loads(request.form.get("grid_json") or "{}")
    except ValueError:
        grid = {}

    blocks = []
    for day_str, slotmap in grid.items():
        try:
            day = int(day_str)
        except (TypeError, ValueError):
            continue
        slot_prefs = {}
        for s, p in (slotmap or {}).items():
            if p in ("available", "preferred"):
                try:
                    slot_prefs[int(s)] = p
                except (TypeError, ValueError):
                    continue
        for sm, em, pref in compress_slots(slot_prefs, geo["slot_minutes"], geo["start_min"]):
            blocks.append((day, sm, em, pref))

    av.save_availability_set(user["employee_id"], period_type, eff_from, eff_to,
                             request.form.get("note", ""), blocks)
    flash("Availability submitted. Thanks!", "info")
    return redirect(url_for("availability.my_availability"))


# ---- staff: time off -------------------------------------------------------

@bp.route("/my/availability/check-note", methods=["POST"])
@login_required
def check_note():
    loc = default_location_id()
    settings = st.get_app_settings(loc)
    proposed = None
    if ai_client.is_configured():
        proposed = ai_parse.parse_note(
            request.form.get("note", ""),
            settings.get("semester_start"), settings.get("semester_end"), date.today())
    proposed_json = None
    if proposed:
        proposed_json = json.dumps([
            {"start": p["start"].isoformat(timespec="minutes"),
             "end": p["end"].isoformat(timespec="minutes"), "reason": p["reason"]}
            for p in proposed
        ])
    return render_template("availability/_parsed.html",
                           configured=ai_client.is_configured(),
                           proposed=proposed, proposed_json=proposed_json)


@bp.route("/my/availability/confirm-timeoff", methods=["POST"])
@login_required
def confirm_parsed_timeoff():
    user = current_user()
    try:
        items = json.loads(request.form.get("proposed_json") or "[]")
    except ValueError:
        items = []
    n = 0
    for it in items if isinstance(items, list) else []:
        s, e = _parse_dt(it.get("start")), _parse_dt(it.get("end"))
        if s and e and e > s:
            av.create_time_off(user["employee_id"], s, e, (it.get("reason") or "")[:200])
            n += 1
    flash(f"Added {n} time-off request(s) from your note." if n else "Nothing to add.", "info")
    return redirect(url_for("availability.my_time_off"))


@bp.route("/my/time-off")
@login_required
def my_time_off():
    user = current_user()
    return render_template("availability/time_off.html",
                           requests=av.list_time_off(user["employee_id"]))


@bp.route("/my/time-off", methods=["POST"])
@login_required
def request_time_off():
    user = current_user()
    start = _parse_dt(request.form.get("start_datetime"))
    end = _parse_dt(request.form.get("end_datetime"))
    if not start or not end or end <= start:
        flash("Enter a valid start and end (end must be after start).", "error")
    else:
        av.create_time_off(user["employee_id"], start, end, request.form.get("reason", ""))
        flash("Time-off request submitted.", "info")
    return redirect(url_for("availability.my_time_off"))


# ---- owner: dashboard + approvals ------------------------------------------

@bp.route("/availability")
@owner_required
def dashboard():
    loc = default_location_id()
    return render_template(
        "availability/dashboard.html",
        status=av.submission_status(loc),
        pending=av.list_pending_time_off(loc),
        app_settings=st.get_app_settings(loc),
        day_labels=DAY_LABELS,
    )


@bp.route("/time-off/<time_off_id>/approve", methods=["POST"])
@owner_required
def approve_time_off(time_off_id):
    av.set_time_off_status(time_off_id, "approved")
    flash("Time-off approved.", "info")
    return redirect(url_for("availability.dashboard"))


@bp.route("/time-off/<time_off_id>/deny", methods=["POST"])
@owner_required
def deny_time_off(time_off_id):
    av.set_time_off_status(time_off_id, "denied")
    flash("Time-off denied.", "info")
    return redirect(url_for("availability.dashboard"))
