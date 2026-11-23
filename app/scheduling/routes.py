from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

from flask import Response, abort, flash, redirect, render_template, request, url_for

from . import bp, offers, service
from .. import notify
from ..ai import client as ai_client
from ..auth.decorators import login_required, owner_required
from ..auth.session import current_user
from ..availability.service import next_monday
from ..people.service import default_location_id, list_positions
from ..settings import service as settings_service

def db_latest_shift(schedule_id, employee_id):
    """The shift just added for this person (for the change log)."""
    from .. import db
    rows = db.query("select id from shifts where schedule_id=%s::uuid and employee_id=%s::uuid "
                    "order by created_at desc limit 1", (str(schedule_id), str(employee_id)))
    return offers.get_shift(rows[0]["id"]) if rows else None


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
            changes=offers.changes_for_schedule(sched["id"]),
            offers_waiting=len(offers.offers_for_review()["waiting"]),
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
    people = {s["employee_id"] for s in service.list_shifts(schedule_id)}
    wk = sched["week_start"]
    notify.send(people, f"Your Luxor shifts for the week of {wk.strftime('%b')} {wk.day}",
                f"The schedule for the week of {wk.strftime('%B')} {wk.day} is out. Open Luxor Ops to see your shifts.",
                url_for("scheduling.my_shifts", week=wk.isoformat()))
    flash("Published. Everyone on it has been told.", "info")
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
    reason = (request.form.get("reason") or "").strip()
    published = sched["status"] == "published"
    if not (day in range(7) and start is not None and end is not None and end > start and emp):
        flash("Enter a valid shift (employee, day, start before end).", "error")
    elif published and not reason:
        flash("This schedule is already published. Say why you're adding the shift.", "error")
    else:
        service.add_shift(schedule_id, loc, sched["week_start"], emp, pos, day, start, end)
        if published:
            shift = db_latest_shift(schedule_id, emp)
            if shift:
                text = offers.summary(shift)
                offers.log_change(schedule_id, emp, current_user()["employee_id"], "added", text, reason)
                notify.send([emp], "A shift was added for you",
                            f"You now work {text}.\nWhy: {reason}", url_for("scheduling.my_shifts", week=sched["week_start"].isoformat()))
        flash("Shift added (locked).", "info")
    return redirect(url_for("scheduling.schedule", week=sched["week_start"].isoformat()))


@bp.route("/shift/<shift_id>/delete", methods=["POST"])
@owner_required
def delete_shift(shift_id):
    shift = offers.get_shift(shift_id)
    if not shift:
        abort(404)
    reason = (request.form.get("reason") or "").strip()
    if shift["schedule_status"] == "published":
        if not reason:
            flash("This schedule is already published. Say why you're removing the shift.", "error")
            return redirect(url_for("scheduling.schedule", week=request.form.get("week", "")))
        text = offers.summary(shift)
        offers.log_change(shift["schedule_id"], shift["employee_id"], current_user()["employee_id"],
                          "removed", text, reason)
        notify.send([shift["employee_id"]], "One of your shifts was removed",
                    f"You no longer work {text}.\nWhy: {reason}",
                    url_for("scheduling.my_shifts", week=shift["week_start"].isoformat()))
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
    shifts = service.staff_published_shifts(user["employee_id"], week)
    for s in shifts:
        s["offer"] = offers.live_offer_for_shift(s["id"])
    return render_template(
        "scheduling/my_shifts.html",
        shifts=shifts, now=datetime.now(timezone.utc),
        week=week, prev_week=week - timedelta(days=7), next_week=week + timedelta(days=7),
        day_labels=DAY_LABELS,
        changes=offers.changes_for_employee(user["employee_id"], week),
        up_for_grabs=len(offers.offers_open_to(user["employee_id"])),
        coworkers=service.schedulable_employees(default_location_id()),
    )


# ---- shift offers ----------------------------------------------------------

@bp.route("/my/shifts/<shift_id>/offer", methods=["POST"])
@login_required
def offer_shift(shift_id):
    me = current_user()["employee_id"]
    shift = offers.get_shift(shift_id)
    back = redirect(url_for("scheduling.my_shifts", week=request.form.get("week", "")))
    if not shift or str(shift["employee_id"]) != me or shift["schedule_status"] != "published":
        flash("You can only offer your own published shifts.", "error")
        return back
    if shift["start_datetime"] <= datetime.now(timezone.utc):
        flash("That shift has already started.", "error")
        return back
    if offers.live_offer_for_shift(shift_id):
        flash("That shift is already offered.", "error")
        return back
    to = request.form.get("offered_to") or None
    if to:
        problem = offers.can_take(to, shift)
        if problem:
            flash(f"They can't take it: {problem}", "error")
            return back
    offers.create_offer(shift, me, to, request.form.get("note", ""))
    text = offers.summary(shift)
    who = current_user()["name"]
    if to:
        notify.send([to], f"{who} asked you to take a shift",
                    f"{who} can't work {text} and asked if you can take it.", url_for("scheduling.offers_mine"))
        flash("Offered. They'll get a message; the owner approves once they take it.", "info")
    else:
        notify.send([c["id"] for c in offers.coworkers_for(shift)], "A shift is up for grabs",
                    f"{who} can't work {text}. First to take it gets it, once it's approved.",
                    url_for("scheduling.offers_mine"))
        flash("Offered to everyone who can work it. The owner approves once someone takes it.", "info")
    return back


@bp.route("/my/offers")
@login_required
def offers_mine():
    me = current_user()["employee_id"]
    return render_template("scheduling/my_offers.html", available=offers.offers_open_to(me),
                           mine=offers.offers_made_by(me), day_labels=DAY_LABELS)


@bp.route("/offers/<offer_id>/take", methods=["POST"])
@login_required
def take_offer(offer_id):
    me = current_user()
    offer = offers.get_offer(offer_id)
    if not offer or offer["status"] != "open" or (offer["offered_to"] and str(offer["offered_to"]) != me["employee_id"]):
        flash("That shift isn't available any more.", "error")
        return redirect(url_for("scheduling.offers_mine"))
    shift = offers.get_shift(offer["shift_id"])
    problem = offers.can_take(me["employee_id"], shift) if shift else "That shift no longer exists."
    if problem:
        flash(problem, "error")
    elif offers.take(offer_id, me["employee_id"]):
        text = offers.summary(shift)
        notify.send([offer["offered_by"]], f"{me['name']} took your shift",
                    f"{me['name']} took {text}. It's yours until the owner approves.", url_for("scheduling.offers_mine"))
        notify.send(notify.owners_and_managers(), "A shift swap needs your approval",
                    f"{me['name']} wants to take {offer['offered_by_name']}'s shift: {text}.",
                    url_for("scheduling.offers_review"))
        flash("Taken. It's yours once the owner approves; you'll get a message.", "info")
    else:
        flash("Someone else just took it.", "error")
    return redirect(url_for("scheduling.offers_mine"))


@bp.route("/offers/<offer_id>/cancel", methods=["POST"])
@login_required
def cancel_offer(offer_id):
    if offers.cancel(offer_id, current_user()["employee_id"]):
        flash("Offer withdrawn. The shift is still yours.", "info")
    return redirect(request.form.get("next") or url_for("scheduling.offers_mine"))


@bp.route("/schedule/offers")
@owner_required
def offers_review():
    return render_template("scheduling/offers_review.html", **offers.offers_for_review(), day_labels=DAY_LABELS)


@bp.route("/offers/<offer_id>/approve", methods=["POST"])
@owner_required
def approve_offer(offer_id):
    offer = offers.get_offer(offer_id)
    error = offers.approve(offer_id, current_user()["employee_id"])
    if error:
        flash(error, "error")
    else:
        text = f"{DAY_LABELS[offer['start_datetime'].weekday()]} {offer['start_datetime'].strftime('%b')} {offer['start_datetime'].day}"
        notify.send([offer["taken_by"]], "Shift approved: it's yours",
                    f"You're now working {offer['offered_by_name']}'s shift on {text}.", url_for("scheduling.my_shifts"))
        notify.send([offer["offered_by"]], "Your shift swap was approved",
                    f"{offer['taken_by_name']} is now working your shift on {text}.", url_for("scheduling.my_shifts"))
        flash(f"Approved. {offer['taken_by_name']} now has the shift.", "info")
    return redirect(url_for("scheduling.offers_review"))


@bp.route("/offers/<offer_id>/decline", methods=["POST"])
@owner_required
def decline_offer(offer_id):
    offer = offers.get_offer(offer_id)
    if offer and offers.decline(offer_id, current_user()["employee_id"]):
        notify.send([offer["offered_by"], offer["taken_by"]], "Shift swap not approved",
                    f"The swap of {offer['offered_by_name']}'s shift to {offer['taken_by_name']} wasn't approved. "
                    "The shift stays with " + offer["offered_by_name"] + ".", url_for("scheduling.my_shifts"))
        flash("Declined. The shift stays with the original person.", "info")
    return redirect(url_for("scheduling.offers_review"))
