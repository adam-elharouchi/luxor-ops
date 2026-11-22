from __future__ import annotations

from flask import abort, flash, redirect, render_template, request, url_for

from . import bp, service
from ..auth.decorators import owner_required
from ..auth.session import current_user

VALID_ROLES = {"owner", "staff"}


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
    return value if value in VALID_ROLES else "staff"


# ---- Staff -----------------------------------------------------------------

@bp.route("/staff")
@owner_required
def staff_list():
    return render_template(
        "people/staff.html",
        employees=service.list_employees(),
        positions=service.list_positions(),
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
            _float_or(request.form.get("hourly_rate")),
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
    # The admin role is set only in the database; editing the record keeps it.
    role = "admin" if emp["role"] == "admin" else _role(request.form.get("role", "staff"))
    try:
        service.update_employee(
            employee_id,
            name,
            email,
            role,
            _float_or(request.form.get("hourly_rate")),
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
    if emp["role"] == "admin":
        flash("The admin account can't be deleted here.", "error")
    elif str(emp["id"]) == current_user()["employee_id"]:
        flash("You can't delete your own account.", "error")
    elif emp["role"] == "owner" and emp["active"] and service.active_owner_count() <= 1:
        flash("That's the only owner. Make someone else an owner first.", "error")
    else:
        service.delete_employee(employee_id)
        flash(f"Deleted {emp['name']}, with their shifts, availability and timesheets.", "info")
    return redirect(url_for("people.staff_list"))


# ---- Positions -------------------------------------------------------------

@bp.route("/positions")
@owner_required
def positions_list():
    return render_template("people/positions.html", positions=service.list_positions())


@bp.route("/positions", methods=["POST"])
@owner_required
def positions_create():
    name = (request.form.get("name") or "").strip()
    if not name:
        flash("Position name is required.", "error")
    else:
        service.create_position(service.default_location_id(), name)
        flash(f"Added position {name}.", "info")
    return redirect(url_for("people.positions_list"))


@bp.route("/positions/<position_id>/delete", methods=["POST"])
@owner_required
def positions_delete(position_id):
    service.delete_position(position_id)
    flash("Position removed.", "info")
    return redirect(url_for("people.positions_list"))
