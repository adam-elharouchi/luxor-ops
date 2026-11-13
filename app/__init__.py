"""Luxor Ops Flask application (app factory pattern).

Each operational module (scheduling, inventory, sales) is a blueprint so the
pieces stay independent and explainable. See docs/DECISIONS.md.
"""
from __future__ import annotations

from dotenv import load_dotenv
from flask import Flask

from . import db
from .config import build_config


def create_app() -> Flask:
    # Load .env before reading any configuration so local dev "just works".
    load_dotenv()

    app = Flask(__name__)
    app.config.from_mapping(build_config())

    # Initialise the database connection pool. If DATABASE_URL is empty the app
    # still boots (so the landing page can explain what to configure).
    db.init_pool(app.config["DATABASE_URL"])

    from .main import bp as main_bp

    app.register_blueprint(main_bp)

    return app
