"""Inventory data access. Pulls DB data and runs the pure math in calc.py."""
from __future__ import annotations

from typing import Optional

from .. import db
from . import calc


def _num(v, default=0.0):
    try:
        return float(v)
    except (TypeError, ValueError):
        return default


# ---- estimated stock -------------------------------------------------------

def _last_count(ingredient_id):
    rows = db.query(
        "select counted_qty, counted_at from stock_counts where ingredient_id=%s::uuid "
        "order by counted_at desc limit 1", (ingredient_id,))
    return rows[0] if rows else None


def _deliveries_since(ingredient_id, since):
    return _num(db.query(
        "select coalesce(sum(qty),0) as q from deliveries where ingredient_id=%s::uuid and received_at > %s",
        (ingredient_id, since))[0]["q"])


def _usage_since(ingredient_id, since):
    return _num(db.query(
        """
        select coalesce(sum(sli.quantity * r.quantity), 0) as u
        from sales_line_items sli
        join sales_orders so on so.id = sli.order_id
        join menu_items mi on mi.clover_item_id = sli.clover_item_id
        join recipes r on r.menu_item_id = mi.id
        where r.ingredient_id=%s::uuid and so.ordered_at > %s
        """,
        (ingredient_id, since))[0]["u"])


def estimated_stock(ingredient_id) -> Optional[float]:
    lc = _last_count(ingredient_id)
    if not lc:
        return None
    return calc.estimated_stock(
        _num(lc["counted_qty"]),
        _deliveries_since(ingredient_id, lc["counted_at"]),
        _usage_since(ingredient_id, lc["counted_at"]),
    )


def list_ingredients(location_id):
    rows = db.query(
        "select * from ingredients where location_id=%s::uuid order by storage_area nulls last, name",
        (location_id,))
    out = []
    for r in rows:
        est = estimated_stock(r["id"])
        d = dict(r)
        d["estimated_stock"] = round(est, 1) if est is not None else None
        d["status"] = calc.status(est, _num(r["reorder_point"]), _num(r["par_level"]))
        out.append(d)
    return out


def reorder_list(location_id):
    out = []
    for r in list_ingredients(location_id):
        est = r["estimated_stock"]
        if est is not None and est <= _num(r["reorder_point"]):
            out.append({**r, "suggested_qty": round(calc.reorder_qty(_num(r["par_level"]), est), 1)})
    out.sort(key=lambda x: x["suggested_qty"], reverse=True)
    return out


# ---- variance --------------------------------------------------------------

def variance_report(location_id):
    rows = db.query("select * from ingredients where location_id=%s::uuid", (location_id,))
    out = []
    for r in rows:
        counts = db.query(
            "select counted_qty, counted_at from stock_counts where ingredient_id=%s::uuid "
            "order by counted_at desc limit 2", (r["id"],))
        if len(counts) < 2:
            continue
        recent, prev = counts[0], counts[1]
        deliveries_between = _num(db.query(
            "select coalesce(sum(qty),0) as q from deliveries where ingredient_id=%s::uuid "
            "and received_at > %s and received_at <= %s",
            (r["id"], prev["counted_at"], recent["counted_at"]))[0]["q"])
        usage_between = _num(db.query(
            """
            select coalesce(sum(sli.quantity * rc.quantity), 0) as u
            from sales_line_items sli
            join sales_orders so on so.id = sli.order_id
            join menu_items mi on mi.clover_item_id = sli.clover_item_id
            join recipes rc on rc.menu_item_id = mi.id
            where rc.ingredient_id=%s::uuid and so.ordered_at > %s and so.ordered_at <= %s
            """,
            (r["id"], prev["counted_at"], recent["counted_at"]))[0]["u"])
        expected = _num(prev["counted_qty"]) + deliveries_between - usage_between
        var_units = calc.variance(expected, _num(recent["counted_qty"]))
        out.append({
            "name": r["name"], "unit": r["unit"],
            "variance_units": round(var_units, 1),
            "variance_dollars": calc.to_dollars(var_units, _num(r["unit_cost"])),
            "period_start": prev["counted_at"], "period_end": recent["counted_at"],
        })
    out.sort(key=lambda x: abs(x["variance_dollars"]), reverse=True)
    return out


# ---- ingredients CRUD ------------------------------------------------------

def get_ingredient(ingredient_id):
    rows = db.query("select * from ingredients where id=%s::uuid", (ingredient_id,))
    return rows[0] if rows else None


def create_ingredient(location_id, form):
    db.execute(
        """
        insert into ingredients (location_id, name, unit, unit_cost, par_level, reorder_point, supplier, storage_area)
        values (%s::uuid, %s, %s, %s, %s, %s, %s, %s)
        """,
        (location_id, (form.get("name") or "").strip(), form.get("unit", "each"),
         _num(form.get("unit_cost")), _num(form.get("par_level")), _num(form.get("reorder_point")),
         (form.get("supplier") or "").strip() or None, (form.get("storage_area") or "").strip() or None))


def update_ingredient(ingredient_id, form):
    db.execute(
        """
        update ingredients set name=%s, unit=%s, unit_cost=%s, par_level=%s, reorder_point=%s,
            supplier=%s, storage_area=%s
        where id=%s::uuid
        """,
        ((form.get("name") or "").strip(), form.get("unit", "each"), _num(form.get("unit_cost")),
         _num(form.get("par_level")), _num(form.get("reorder_point")),
         (form.get("supplier") or "").strip() or None, (form.get("storage_area") or "").strip() or None,
         ingredient_id))


# ---- recipes ---------------------------------------------------------------

def list_menu_items(location_id):
    return db.query("select * from menu_items where location_id=%s::uuid order by name", (location_id,))


def get_menu_item(menu_item_id):
    rows = db.query("select * from menu_items where id=%s::uuid", (menu_item_id,))
    return rows[0] if rows else None


def recipe_for(menu_item_id):
    return db.query(
        """
        select r.id, r.quantity, i.id as ingredient_id, i.name, i.unit
        from recipes r join ingredients i on i.id = r.ingredient_id
        where r.menu_item_id=%s::uuid order by i.name
        """,
        (menu_item_id,))


def add_recipe_line(menu_item_id, ingredient_id, qty):
    db.execute(
        """
        insert into recipes (menu_item_id, ingredient_id, quantity) values (%s::uuid, %s::uuid, %s)
        on conflict (menu_item_id, ingredient_id) do update set quantity=excluded.quantity
        """,
        (menu_item_id, ingredient_id, _num(qty)))


def delete_recipe_line(recipe_id):
    db.execute("delete from recipes where id=%s::uuid", (recipe_id,))


# ---- counts & deliveries ---------------------------------------------------

def ingredients_by_area(location_id):
    rows = list_ingredients(location_id)
    areas: dict = {}
    for r in rows:
        areas.setdefault(r["storage_area"] or "Other", []).append(r)
    return [{"area": a, "ingredients": items} for a, items in sorted(areas.items())]


def record_counts(form, counted_by):
    n = 0
    for key, value in form.items():
        if not key.startswith("count_"):
            continue
        value = (value or "").strip()
        if value == "":
            continue
        ingredient_id = key[len("count_"):]
        db.execute(
            "insert into stock_counts (ingredient_id, counted_qty, counted_by) values (%s::uuid, %s, %s::uuid)",
            (ingredient_id, _num(value), counted_by))
        n += 1
    return n


def record_delivery(ingredient_id, qty, unit_cost, received_by):
    db.execute(
        "insert into deliveries (ingredient_id, qty, unit_cost, received_by) values (%s::uuid, %s, %s, %s::uuid)",
        (ingredient_id, _num(qty), _num(unit_cost), received_by))


def recent_deliveries(location_id, limit=20):
    return db.query(
        """
        select d.qty, d.unit_cost, d.received_at, i.name, i.unit
        from deliveries d join ingredients i on i.id = d.ingredient_id
        where i.location_id=%s::uuid order by d.received_at desc limit %s
        """,
        (location_id, limit))
