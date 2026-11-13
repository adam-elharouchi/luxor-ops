from __future__ import annotations

from flask import jsonify, render_template

from . import bp
from .. import db
from ..auth.decorators import login_required
from ..auth.session import current_user
from ..people import service as people


@bp.route("/healthz")
def healthz():
    """Liveness/readiness probe (public)."""
    return jsonify({"status": "ok", "db": db.ping()})


@bp.route("/")
@login_required
def index():
    """Role-aware home: owner dashboard shortcuts, or a staff member's profile."""
    user = current_user()
    if user["role"] == "owner":
        return render_template(
            "index.html",
            staff_count=people.count_active_employees(),
            positions=people.list_positions(),
        )
    return render_template("index.html", profile=people.get_employee(user["employee_id"]))
