from __future__ import annotations

import json

from flask import flash, redirect, render_template, request, url_for

from . import bp, service
from ..auth.decorators import owner_required
from ..people.service import default_location_id


@bp.route("/dashboard")
@owner_required
def dashboard():
    return render_template("sales/dashboard.html", d=service.dashboard(default_location_id()))


@bp.route("/sales/import")
@owner_required
def import_page():
    return render_template("sales/import.html")


@bp.route("/sales/import/clover", methods=["POST"])
@owner_required
def import_clover():
    f = request.files.get("file")
    if not f or not f.filename:
        flash("Choose a Clover JSON file.", "error")
        return redirect(url_for("sales.import_page"))
    try:
        data = json.loads(f.read().decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        flash("That file isn't valid JSON.", "error")
        return redirect(url_for("sales.import_page"))
    res = service.import_clover(default_location_id(), data)
    flash(f"Clover: imported {res['imported']} new orders ({res['skipped']} already present).", "info")
    return redirect(url_for("sales.import_page"))


@bp.route("/sales/import/sling", methods=["POST"])
@owner_required
def import_sling():
    f = request.files.get("file")
    if not f or not f.filename:
        flash("Choose a Sling CSV file.", "error")
        return redirect(url_for("sales.import_page"))
    try:
        text = f.read().decode("utf-8-sig")
    except UnicodeDecodeError:
        flash("Couldn't read that file as text.", "error")
        return redirect(url_for("sales.import_page"))
    res = service.import_sling(default_location_id(), text)
    msg = f"Sling: imported {res['imported']} timesheets."
    if res["unmatched"]:
        msg += f" Unmatched staff: {', '.join(res['unmatched'][:6])}."
    flash(msg, "info")
    return redirect(url_for("sales.import_page"))


@bp.route("/coverage/suggest")
@owner_required
def suggest():
    return render_template("sales/suggest_coverage.html",
                           rows=service.suggest_coverage(default_location_id()))


@bp.route("/coverage/suggest/apply", methods=["POST"])
@owner_required
def suggest_apply():
    n = service.apply_suggested_coverage(request.form)
    flash(f"Updated ideal staffing for {n} coverage band(s).", "info")
    return redirect(url_for("settings.coverage"))
