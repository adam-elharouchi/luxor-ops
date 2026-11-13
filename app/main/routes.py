from __future__ import annotations

from flask import current_app, jsonify, render_template

from . import bp
from .. import db


@bp.route("/healthz")
def healthz():
    """Liveness/readiness probe used by Render and for quick checks."""
    return jsonify({"status": "ok", "db": db.ping()})


@bp.route("/")
def index():
    """Phase 0 landing page: proves the DB connection and shows seeded data."""
    database_configured = bool(current_app.config["DATABASE_URL"])
    db_ok = db.ping()
    employees: list = []
    location = None

    if db_ok:
        try:
            employees = db.query(
                """
                SELECT e.name, e.role, e.hourly_rate, l.name AS location
                FROM employees e
                LEFT JOIN locations l ON l.id = e.location_id
                ORDER BY e.role DESC, e.name
                """
            )
            rows = db.query("SELECT name FROM locations ORDER BY name LIMIT 1")
            location = rows[0]["name"] if rows else None
        except Exception:
            # Tables may not exist yet (migrations not applied). Page still renders.
            pass

    return render_template(
        "index.html",
        database_configured=database_configured,
        db_ok=db_ok,
        employees=employees,
        location=location,
    )
