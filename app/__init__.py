"""Luxor Ops Flask application (app factory pattern).

Each operational module (auth, people, scheduling, inventory, sales) is a
blueprint so the pieces stay independent and explainable. See docs/DECISIONS.md.
"""
from __future__ import annotations

from datetime import timedelta

from dotenv import load_dotenv
from flask import Flask, render_template, request
from werkzeug.middleware.proxy_fix import ProxyFix

from . import db
from .auth.session import current_user, impersonator, refresh_session_user
from .config import build_config
from .access import register_access_gate
from .security import csrf_token, register_csrf


def create_app() -> Flask:
    load_dotenv()

    app = Flask(__name__)
    app.config.from_mapping(build_config())
    app.permanent_session_lifetime = timedelta(days=14)
    # Behind the host's proxy: trust its X-Forwarded-Proto/Host so emailed
    # links are built as https://<real host>.
    app.wsgi_app = ProxyFix(app.wsgi_app, x_proto=1, x_host=1)
    if app.config["ENV"] == "production":
        app.config.update(SESSION_COOKIE_SECURE=True, SESSION_COOKIE_SAMESITE="Lax")

    db.init_pool(app.config["DATABASE_URL"])

    register_csrf(app)
    register_access_gate(app)

    @app.before_request
    def _check_signed_in_user():
        # A removed staff member loses access at once, and a role change applies
        # at once, instead of waiting for the two-week session to run out.
        from . import reminders
        reminders.start(app)            # per worker process, after the fork
        if request.endpoint not in ("static", "main.healthz"):
            refresh_session_user()

    @app.context_processor
    def inject_globals():
        from . import nav
        user, imp = current_user(), impersonator()
        from .auth.session import can_see_pay
        return {"current_user": user, "impersonator": imp, "csrf_token": csrf_token,
                "menu": nav.build(user, imp), "can_see_pay": can_see_pay(user)}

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
