from __future__ import annotations

from flask import abort, flash, redirect, render_template, request, url_for

from . import bp, service
from ..auth.decorators import owner_required, pay_required
from ..auth.session import can_see_pay, current_user

VALID_ROLES = {"owner", "manager", "staff"}


def _int_or(value, default=None):
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _float_or(value, default=0.0):
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _role(value: str) -> str:
    """Owners can give any role; a manager can make staff or managers, not owners."""
    allowed = VALID_ROLES if can_see_pay(current_user()) else {"manager", "staff"}
    return value if value in allowed else "staff"


def _manager_blocked(emp) -> bool:
    """Managers don't change the owner's or the admin's account."""
    if not can_see_pay(current_user()) and emp["role"] in ("owner", "admin"):
        flash("Only the owner can change the owner's account.", "error")
        return True
    return False


# ---- Staff -----------------------------------------------------------------

@bp.route("/staff")
@owner_required
def staff_list():
    from ..availability import service as av
    from ..settings import service as st
    loc = service.default_location_id()
    week = av.next_monday()
    return render_template(
        "people/staff.html",
        employees=service.list_employees(),
        positions=service.list_positions(),
        submitted=av.submitted_ids(week),
        avail_week=week,
        pending=av.list_pending_time_off(loc),
        app_settings=st.get_app_settings(loc),
        day_labels=["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"],
    )


@bp.route("/staff", methods=["POST"])
@owner_required
def staff_create():
    name = (request.form.get("name") or "").strip()
    email = (request.form.get("email") or "").strip()
    if not name or not email:
        flash("Name and email are required.", "error")
        return redirect(url_for("people.staff_list"))
    try:
        service.create_employee(
            service.default_location_id(),
            name,
            email,
            _role(request.form.get("role", "staff")),
            _float_or(request.form.get("hourly_rate")) if can_see_pay(current_user()) else 0,
            _int_or(request.form.get("max_hours_per_week"), 40),
            _int_or(request.form.get("min_hours_per_week")),
        )
        flash(f"Added {name}.", "info")
    except Exception:
        flash("Could not add staff — is that email already in use?", "error")
    return redirect(url_for("people.staff_list"))


@bp.route("/staff/<employee_id>/edit")
@owner_required
def staff_edit(employee_id):
    emp = service.get_employee(employee_id)
    if not emp:
        abort(404)
    if _manager_blocked(emp):
        return redirect(url_for("people.staff_list"))
    return render_template(
        "people/staff_edit.html", emp=emp, positions=service.list_positions()
    )


@bp.route("/staff/<employee_id>", methods=["POST"])
@owner_required
def staff_update(employee_id):
    emp = service.get_employee(employee_id)
    if not emp:
        abort(404)
    name = (request.form.get("name") or "").strip()
    email = (request.form.get("email") or "").strip()
    if not name or not email:
        flash("Name and email are required.", "error")
        return redirect(url_for("people.staff_edit", employee_id=employee_id))
    if _manager_blocked(emp):
        return redirect(url_for("people.staff_list"))
    # The admin role is set only in the database; editing the record keeps it.
    role = "admin" if emp["role"] == "admin" else _role(request.form.get("role", "staff"))
    # Pay is owner-only: a manager's save keeps the current rate.
    rate = _float_or(request.form.get("hourly_rate")) if can_see_pay(current_user()) else emp["hourly_rate"]
    try:
        service.update_employee(
            employee_id,
            name,
            email,
            role,
            rate,
            _int_or(request.form.get("max_hours_per_week"), 40),
            _int_or(request.form.get("min_hours_per_week")),
        )
        service.set_positions(employee_id, request.form.getlist("position_ids"))
        service.set_qualifications(
            employee_id,
            request.form.get("can_open") == "on",
            request.form.get("can_close") == "on",
        )
        flash(f"Saved {name}.", "info")
    except Exception:
        flash("Could not save — is that email already in use?", "error")
        return redirect(url_for("people.staff_edit", employee_id=employee_id))
    return redirect(url_for("people.staff_list"))


@bp.route("/staff/<employee_id>/toggle-active", methods=["POST"])
@owner_required
def staff_toggle_active(employee_id):
    emp = service.get_employee(employee_id)
    if not emp:
        abort(404)
    if emp["role"] == "admin":
        flash("The admin account can't be deactivated here.", "error")
        return redirect(url_for("people.staff_list"))
    if _manager_blocked(emp):
        return redirect(url_for("people.staff_list"))
    service.set_active(employee_id, not emp["active"])
    verb = "Reactivated" if not emp["active"] else "Deactivated"
    flash(f"{verb} {emp['name']}.", "info")
    return redirect(url_for("people.staff_list"))


@bp.route("/staff/<employee_id>/delete", methods=["POST"])
@owner_required
def staff_delete(employee_id):
    emp = service.get_employee(employee_id)
    if not emp:
        abort(404)
    if _manager_blocked(emp):
        pass
    elif emp["role"] == "admin":
        flash("The admin account can't be deleted here.", "error")
    elif str(emp["id"]) == current_user()["employee_id"]:
        flash("You can't delete your own account.", "error")
    elif emp["role"] == "owner" and emp["active"] and service.active_owner_count() <= 1:
        flash("That's the only owner. Make someone else an owner first.", "error")
    else:
        service.delete_employee(employee_id)
        flash(f"Deleted {emp['name']}, with their shifts, availability and timesheets.", "info")
    return redirect(url_for("people.staff_list"))


# ---- Pay (owner and admin only) ----------------------------------------------

@bp.route("/staff/pay")
@pay_required
def pay():
    from datetime import date, timedelta
    try:
        week = date.fromisoformat(request.args.get("week", ""))
    except ValueError:
        today = date.today()
        week = today - timedelta(days=today.weekday())
    week = week - timedelta(days=week.weekday())
    loc = service.default_location_id()
    return render_template("people/pay.html", week=week, prev_week=week - timedelta(days=7),
                           next_week=week + timedelta(days=7), p=service.pay_for_week(loc, week),
                           trend=service.weekly_pay_totals(loc, week))


# ---- Positions -------------------------------------------------------------

@bp.route("/positions")
@owner_required
def positions_list():
    return redirect(url_for("settings.settings_home") + "#positions")


@bp.route("/positions", methods=["POST"])
@owner_required
def positions_create():
    name = (request.form.get("name") or "").strip()
    if not name:
        flash("Position name is required.", "error")
    else:
        service.create_position(service.default_location_id(), name)
        flash(f"Added position {name}.", "info")
    return redirect(url_for("settings.settings_home") + "#positions")


@bp.route("/positions/<position_id>/delete", methods=["POST"])
@owner_required
def positions_delete(position_id):
    service.delete_position(position_id)
    flash("Position removed.", "info")
    return redirect(url_for("settings.settings_home") + "#positions")
