"""Settings module (Phase 2): owner configuration of operating hours, shift
rules, coverage requirements, semester dates, and the submission deadline."""
from flask import Blueprint

bp = Blueprint("settings", __name__)

from . import routes  # noqa: E402,F401
