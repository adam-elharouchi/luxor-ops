"""Unit tests for the pure inventory math. No database required."""
from __future__ import annotations

from app.inventory import calc


# clover ids
LATTE, CAPP, CROISSANT = "m-latte", "m-capp", "m-croissant"
# ingredient ids
MILK, ESPRESSO, PASTRY = "i-milk", "i-espresso", "i-croissant"

RECIPES = [
    (LATTE, MILK, 8.0), (LATTE, ESPRESSO, 0.5),
    (CAPP, MILK, 5.0), (CAPP, ESPRESSO, 0.5),
    (CROISSANT, PASTRY, 1.0),
]


def test_expected_usage_sums_over_recipes():
    lines = [(LATTE, 2), (CAPP, 1), (CROISSANT, 3)]
    usage = calc.expected_usage(lines, RECIPES)
    assert usage[MILK] == 2 * 8 + 1 * 5          # 21 oz
    assert usage[ESPRESSO] == 2 * 0.5 + 1 * 0.5  # 1.5 oz
    assert usage[PASTRY] == 3                     # 3 croissants


def test_expected_usage_ignores_unknown_items():
    assert calc.expected_usage([("unknown", 5)], RECIPES) == {}


def test_estimated_stock():
    # 100 on hand, +40 delivered, -30 used => 110
    assert calc.estimated_stock(100, 40, 30) == 110


def test_variance_and_dollars():
    # expected 50 but only 44 counted => 6 units short (shrinkage)
    v = calc.variance(50, 44)
    assert v == 6
    assert calc.to_dollars(v, 0.04) == 0.24


def test_variance_can_be_negative():
    # counted more than expected (e.g. a missed delivery) => negative variance
    assert calc.variance(40, 45) == -5


def test_reorder_qty_and_status():
    assert calc.reorder_qty(par_level=500, est_stock=120) == 380
    assert calc.reorder_qty(par_level=500, est_stock=600) == 0  # never negative
    assert calc.status(None, 100, 500) == "needs_count"
    assert calc.status(80, 100, 500) == "reorder"   # <= reorder point
    assert calc.status(200, 100, 500) == "low"       # <= half of par (250), above reorder
    assert calc.status(400, 100, 500) == "ok"        # above half of par
