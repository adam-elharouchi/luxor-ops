"""Promotion suggester: the "growth" side of the app. It reads the same sales and
stock data the operations screens use, picks where a promotion would help, and
has the AI draft the wording. calc.py is pure; service.py is the DB adapter."""
from flask import Blueprint

bp = Blueprint("promotions", __name__)

from . import routes  # noqa: E402,F401
