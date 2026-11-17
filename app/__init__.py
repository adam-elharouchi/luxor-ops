"""Luxor Ops Flask application (app factory pattern).

Each operational module (auth, people, scheduling, inventory, sales) is a
blueprint so the pieces stay independent and explainable. See docs/DECISIONS.md.
"""
from __future__ import annotations

from datetime import timedelta

from dotenv import load_dotenv
from flask import Flask, render_template

from . import db
from .auth.session import current_user
from .config import build_config
from .access import register_access_gate
from .security import csrf_token, register_csrf


def create_app() -> Flask:
    load_dotenv()

    app = Flask(__name__)
    app.config.from_mapping(build_config())
    app.permanent_session_lifetime = timedelta(days=14)

    db.init_pool(app.config["DATABASE_URL"])

    register_csrf(app)
    register_access_gate(app)

    @app.context_processor
    def inject_globals():
        return {"current_user": current_user(), "csrf_token": csrf_token}

    from .auth import bp as auth_bp
    from .availability import bp as availability_bp
    from .inventory import bp as inventory_bp
    from .main import bp as main_bp
    from .people import bp as people_bp
    from .promotions import bp as promotions_bp
    from .sales import bp as sales_bp
    from .scheduling import bp as scheduling_bp
    from .settings import bp as settings_bp

    app.register_blueprint(main_bp)
    app.register_blueprint(auth_bp)
    app.register_blueprint(people_bp)
    app.register_blueprint(availability_bp)
    app.register_blueprint(scheduling_bp)
    app.register_blueprint(settings_bp)
    app.register_blueprint(inventory_bp)
    app.register_blueprint(sales_bp)
    app.register_blueprint(promotions_bp)

    for code in (400, 403, 404):
        app.register_error_handler(code, _render_error)

    return app


def _render_error(err):
    code = getattr(err, "code", 500)
    return render_template("errors/error.html", code=code, error=err), code
