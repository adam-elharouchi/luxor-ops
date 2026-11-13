"""Availability module (Phase 2): staff availability submission, time-off, and
the owner's submission dashboard. The resolver in service.py is the contract the
Phase 3 scheduling engine consumes."""
from flask import Blueprint

bp = Blueprint("availability", __name__)

from . import routes  # noqa: E402,F401
