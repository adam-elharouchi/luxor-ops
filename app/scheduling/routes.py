from __future__ import annotations

from datetime import date, timedelta

from flask import Response, abort, flash, redirect, render_template, request, url_for

from . import bp, service
from ..ai import client as ai_client
from ..auth.decorators import login_required, owner_required
from ..auth.session import current_user
from ..availability.service import next_monday
from ..people.service import default_location_id, list_positions
from ..settings import service as settings_service

DAY_LABELS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]


def _parse_week(s):
    try:
        d = date.fromisoformat(s)
        return d - timedelta(days=d.weekday())
    except (TypeError, ValueError):
        return next_monday()


def _parse_hm(s):
    try:
        h, m = (s or "").split(":")
        return int(h) * 60 + int(m)
    except (ValueError, AttributeError):
        return None


# ---- owner: schedule -------------------------------------------------------

@bp.route("/schedule")
@owner_required
def schedule():
    loc = default_location_id()
    week = _parse_week(request.args.get("week"))
    sched = service.get_schedule(loc, week)
    ctx = {
        "week": week,
        "prev_week": week - timedelta(days=7),
        "next_week": week + timedelta(days=7),
        "day_labels": DAY_LABELS,
        "week_dates": [week + timedelta(days=i) for i in range(7)],
        "schedule": sched,
        "employees": service.schedulable_employees(loc),
        "positions": list_positions(),
        "ai_configured": ai_client.is_configured(),
        "week_hours": settings_service.week_hours(loc, week),
    }
    if sched:
        cell = {}
        for s in service.list_shifts(sched["id"]):
            dow = s["start_datetime"].weekday()
            cell.setdefault(str(s["employee_id"]), {}).setdefault(dow, []).append(s)
        ctx.update(
            cell=cell,
            coverage=service.coverage_view(loc, sched["id"]),
            fairness=service.fairness_rows(sched),
            unfilled=service.unfilled_rows(sched),
        )
    return render_template("scheduling/schedule.html", **ctx)


@bp.route("/schedule/generate", methods=["POST"])
@owner_required
def generate():
    loc = default_location_id()
    week = _parse_week(request.form.get("week"))
    _, res = service.generate(loc, week)
    flash(f"Generated ({res.status}): {len(res.shifts)} shifts, {len(res.unfilled)} gaps.", "info")
    return redirect(url_for("scheduling.schedule", week=week.isoformat()))


@bp.route("/schedule/<schedule_id>/regenerate", methods=["POST"])
@owner_required
def regenerate(schedule_id):
    sched = service.get_schedule_by_id(schedule_id)
    if not sched:
        abort(404)
    res = service.regenerate(schedule_id)
    flash(f"Regenerated ({res.status}); locked shifts kept.", "info")
    return redirect(url_for("scheduling.schedule", week=sched["week_start"].isoformat()))


@bp.route("/schedule/<schedule_id>/explain", methods=["POST"])
@owner_required
def explain(schedule_id):
    sched = service.get_schedule_by_id(schedule_id)
    if not sched:
        abort(404)
    if not ai_client.is_configured():
        flash("AI isn't configured. Add GEMINI_API_KEY or ANTHROPIC_API_KEY to enable explanations.", "error")
    else:
        txt = service.explain_now(schedule_id)
        flash("Explanation updated." if txt else "Couldn't generate an explanation — check the API key.", "info")
    return redirect(url_for("scheduling.schedule", week=sched["week_start"].isoformat()))


@bp.route("/schedule/<schedule_id>/publish", methods=["POST"])
@owner_required
def publish(schedule_id):
    sched = service.get_schedule_by_id(schedule_id)
    if not sched:
        abort(404)
    service.publish(schedule_id)
    flash("Published — staff can now see their shifts.", "info")
    return redirect(url_for("scheduling.schedule", week=sched["week_start"].isoformat()))


@bp.route("/schedule/<schedule_id>/shift/add", methods=["POST"])
@owner_required
def add_shift(schedule_id):
    loc = default_location_id()
    sched = service.get_schedule_by_id(schedule_id)
    if not sched:
        abort(404)
    try:
        day = int(request.form.get("day_of_week", "-1"))
    except ValueError:
        day = -1
    start = _parse_hm(request.form.get("start_time"))
    end = _parse_hm(request.form.get("end_time"))
    emp = request.form.get("employee_id")
    pos = request.form.get("position_id") or None
    if day in range(7) and start is not None and end is not None and end > start and emp:
        service.add_shift(schedule_id, loc, sched["week_start"], emp, pos, day, start, end)
        flash("Shift added (locked).", "info")
    else:
        flash("Enter a valid shift (employee, day, start before end).", "error")
    return redirect(url_for("scheduling.schedule", week=sched["week_start"].isoformat()))


@bp.route("/shift/<shift_id>/delete", methods=["POST"])
@owner_required
def delete_shift(shift_id):
    service.delete_shift(shift_id)
    flash("Shift deleted.", "info")
    return redirect(url_for("scheduling.schedule", week=request.form.get("week", "")))


@bp.route("/shift/<shift_id>/toggle-lock", methods=["POST"])
@owner_required
def toggle_lock(shift_id):
    service.toggle_lock(shift_id)
    return redirect(url_for("scheduling.schedule", week=request.form.get("week", "")))


@bp.route("/schedule/<schedule_id>/export.csv")
@owner_required
def export_csv(schedule_id):
    if not service.get_schedule_by_id(schedule_id):
        abort(404)
    return Response(
        service.schedule_csv(schedule_id),
        mimetype="text/csv",
        headers={"Content-Disposition": "attachment; filename=schedule.csv"},
    )


# ---- staff: my shifts ------------------------------------------------------

@bp.route("/my/shifts")
@login_required
def my_shifts():
    user = current_user()
    loc = default_location_id()  # noqa: F841 (kept for symmetry / future multi-location)
    week = _parse_week(request.args.get("week"))
    return render_template(
        "scheduling/my_shifts.html",
        shifts=service.staff_published_shifts(user["employee_id"], week),
        week=week, prev_week=week - timedelta(days=7), next_week=week + timedelta(days=7),
        day_labels=DAY_LABELS,
    )
