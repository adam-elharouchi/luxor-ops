"""Scheduling module (Phase 3).

The CP-SAT engine lives in engine.py as a pure function (inputs in, schedule out,
no DB). service.py is the DB adapter; routes.py is the owner Schedule UI and the
staff "My Shifts" view. See docs/DECISIONS.md.
"""
from flask import Blueprint

bp = Blueprint("scheduling", __name__)

from . import routes  # noqa: E402,F401
