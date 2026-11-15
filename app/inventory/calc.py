"""Pure inventory math. No Flask or DB imports — easy to test and reuse.

The spec's formulas:
  estimated_stock = last_count + deliveries_since - expected_usage_since
  expected_usage  = sum(units_sold * recipe_qty) since the last count
  variance        = expected_stock_at_count - actual_count   (positive = shrinkage)
  reorder_qty     = par_level - estimated_stock
"""
from __future__ import annotations

from typing import Optional


def expected_usage(line_items, recipes) -> dict:
    """line_items: iterable of (clover_item_id, quantity).
    recipes:    iterable of (clover_item_id, ingredient_id, qty_per_unit).
    Returns {ingredient_id: total_usage}."""
    rmap: dict = {}
    for clover_item_id, ingredient_id, qty_per_unit in recipes:
        rmap.setdefault(clover_item_id, []).append((ingredient_id, qty_per_unit))
    usage: dict = {}
    for clover_item_id, quantity in line_items:
        for ingredient_id, qty_per_unit in rmap.get(clover_item_id, []):
            usage[ingredient_id] = usage.get(ingredient_id, 0) + quantity * qty_per_unit
    return usage


def estimated_stock(last_count, deliveries_since, usage_since):
    return last_count + deliveries_since - usage_since


def variance(expected_stock_at_count, actual_count):
    """Positive variance is shrinkage: waste, spillage, comps, or theft."""
    return expected_stock_at_count - actual_count


def to_dollars(units, unit_cost):
    return round(float(units) * float(unit_cost), 2)


def reorder_qty(par_level, est_stock):
    return max(0, par_level - est_stock)


def status(est_stock: Optional[float], reorder_point, par_level) -> str:
    if est_stock is None:
        return "needs_count"
    if est_stock <= reorder_point:
        return "reorder"
    if est_stock <= par_level * 0.5:   # below half of par -> getting low
        return "low"
    return "ok"
