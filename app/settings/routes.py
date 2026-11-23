from __future__ import annotations

from flask import flash, redirect, render_template, request, url_for

from . import bp, service
from ..auth.decorators import owner_required
from ..people.service import default_location_id, list_positions


@bp.route("/settings")
@owner_required
def settings_home():
    loc = default_location_id()
    return render_template(
        "settings/settings.html",
        hours=service.get_operating_hours(loc),
        rules=service.get_shift_rules(loc),
        app_settings=service.get_app_settings(loc),
        days=service.DAYS,
        special_days=service.list_special_days(loc),
        coverage=service.list_coverage(loc),
        positions=list_positions(),
        areas=service.coverage_areas(list_positions()),
    )


@bp.route("/settings/special-days", methods=["POST"])
@owner_required
def special_day_save():
    error = service.save_special_day(default_location_id(), request.form)
    flash(error or "Saved. The schedule for that week will use these hours.", "error" if error else "info")
    return redirect(url_for("settings.settings_home") + "#special-days")


@bp.route("/settings/special-days/<special_day_id>/delete", methods=["POST"])
@owner_required
def special_day_delete(special_day_id):
    service.delete_special_day(special_day_id)
    flash("Removed. That date is back to the usual hours.", "info")
    return redirect(url_for("settings.settings_home") + "#special-days")


@bp.route("/settings/hours", methods=["POST"])
@owner_required
def save_hours():
    service.save_operating_hours(default_location_id(), request.form)
    flash("Operating hours saved.", "info")
    return redirect(url_for("settings.settings_home"))


@bp.route("/settings/rules", methods=["POST"])
@owner_required
def save_rules():
    service.save_shift_rules(default_location_id(), request.form)
    flash("Shift rules saved.", "info")
    return redirect(url_for("settings.settings_home"))


@bp.route("/settings/schedule", methods=["POST"])
@owner_required
def save_schedule_settings():
    service.save_app_settings(default_location_id(), request.form)
    flash("Semester dates and deadline saved.", "info")
    return redirect(url_for("settings.settings_home"))


@bp.route("/coverage")
@owner_required
def coverage():
    return redirect(url_for("settings.settings_home") + "#coverage")


@bp.route("/coverage", methods=["POST"])
@owner_required
def coverage_create():
    try:
        flash(service.create_coverage(default_location_id(), request.form, list_positions()), "info")
    except ValueError as e:
        flash(str(e), "error")
    return redirect(url_for("settings.settings_home") + "#coverage")


@bp.route("/coverage/<coverage_id>/delete", methods=["POST"])
@owner_required
def coverage_delete(coverage_id):
    service.delete_coverage(coverage_id)
    flash("Coverage requirement removed.", "info")
    return redirect(url_for("settings.settings_home") + "#coverage")
