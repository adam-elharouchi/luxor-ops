"""Sales & labor module (Phase 6): Clover/Sling imports and the owner dashboard.
Parsers (clover.py, sling.py) and calc.py are pure; service.py is the DB adapter;
routes.py is the UI. See docs/DECISIONS.md."""
from flask import Blueprint

bp = Blueprint("sales", __name__)

from . import routes  # noqa: E402,F401
