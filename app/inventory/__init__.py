"""Inventory module (Phase 5): ingredients, recipes, counts, deliveries, the
reorder list, and the variance report. The math lives in calc.py (pure); the DB
adapter is service.py; routes.py is the UI. See docs/DECISIONS.md."""
from flask import Blueprint

bp = Blueprint("inventory", __name__)

from . import routes  # noqa: E402,F401
