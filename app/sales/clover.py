"""Parse Clover REST order JSON into normalized rows. Pure (no DB), so the live
Clover API later is just another caller of this function, not a rewrite."""
from __future__ import annotations

from datetime import datetime


def _num(v, default=0):
    try:
        return type(default)(v)
    except (TypeError, ValueError):
        return default


def _orders_list(data):
    if isinstance(data, list):
        return data
    if isinstance(data, dict):
        o = data.get("orders", data)
        if isinstance(o, dict):
            o = o.get("elements", [])
        if isinstance(o, list):
            return o
    return []


def _elements(x):
    if isinstance(x, dict):
        return x.get("elements", []) or []
    if isinstance(x, list):
        return x
    return []


def parse_clover_orders(data) -> list:
    """Return [{clover_order_id, ordered_at, total_cents, employee_clover_id, line_items:[...]}]."""
    out = []
    for o in _orders_list(data):
        if not isinstance(o, dict):
            continue
        oid = o.get("id")
        ct = o.get("createdTime")
        try:
            ordered_at = datetime.fromtimestamp(int(ct) / 1000) if ct is not None else None
        except (TypeError, ValueError, OverflowError, OSError):
            ordered_at = None
        if not oid or not ordered_at:
            continue
        emp = o.get("employee")
        emp_id = emp.get("id") if isinstance(emp, dict) else emp
        lines = []
        for li in _elements(o.get("lineItems")):
            if not isinstance(li, dict):
                continue
            item = li.get("item") if isinstance(li.get("item"), dict) else {}
            lines.append({
                "clover_item_id": item.get("id") or li.get("clover_item_id"),
                "name": li.get("name") or item.get("name"),
                "price_cents": _num(li.get("price", 0), 0),
                "quantity": _num(li.get("quantity", 1), 1) or 1,
            })
        out.append({
            "clover_order_id": str(oid),
            "ordered_at": ordered_at,
            "total_cents": _num(o.get("total", 0), 0),
            "employee_clover_id": str(emp_id) if emp_id else None,
            "line_items": lines,
        })
    return out
