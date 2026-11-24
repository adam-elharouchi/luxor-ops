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


# Usage of one ingredient since a point in time, from sales through the recipes.
_USAGE_SQL = """
    select coalesce(sum(sli.quantity * r.quantity), 0)
    from recipes r
    join menu_items mi on mi.id = r.menu_item_id
    join sales_line_items sli on sli.clover_item_id = mi.clover_item_id
    join sales_orders so on so.id = sli.order_id
    where r.ingredient_id = i.id and so.ordered_at > {after}{until}
"""


def list_ingredients(location_id):
    """Every ingredient with its estimated stock and status, in one query (the
    per-ingredient helpers above cost three round trips each)."""
    rows = db.query(
        f"""
        with last_count as (
            select distinct on (ingredient_id) ingredient_id, counted_qty, counted_at
            from stock_counts order by ingredient_id, counted_at desc
        )
        select i.*, lc.counted_qty as _last_qty,
               (select coalesce(sum(d.qty), 0) from deliveries d
                 where d.ingredient_id = i.id and d.received_at > lc.counted_at) as _delivered,
               ({_USAGE_SQL.format(after="lc.counted_at", until="")}) as _used
        from ingredients i left join last_count lc on lc.ingredient_id = i.id
        where i.location_id=%s::uuid
        order by i.storage_area nulls last, i.name
        """,
        (location_id,))
    out = []
    for r in rows:
        d = dict(r)
        last_qty, delivered, used = d.pop("_last_qty"), d.pop("_delivered"), d.pop("_used")
        est = None if last_qty is None else calc.estimated_stock(_num(last_qty), _num(delivered), _num(used))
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
    """Expected vs counted stock between each ingredient's last two counts."""
    rows = db.query(
        f"""
        with ranked as (
            select ingredient_id, counted_qty, counted_at,
                   row_number() over (partition by ingredient_id order by counted_at desc) as rn
            from stock_counts
        )
        select i.name, i.unit, i.unit_cost,
               recent.counted_qty as recent_qty, recent.counted_at as recent_at,
               prev.counted_qty as prev_qty, prev.counted_at as prev_at,
               (select coalesce(sum(d.qty), 0) from deliveries d
                 where d.ingredient_id = i.id and d.received_at > prev.counted_at
                   and d.received_at <= recent.counted_at) as delivered,
               ({_USAGE_SQL.format(after="prev.counted_at", until=" and so.ordered_at <= recent.counted_at")}) as used
        from ingredients i
        join ranked recent on recent.ingredient_id = i.id and recent.rn = 1
        join ranked prev on prev.ingredient_id = i.id and prev.rn = 2
        where i.location_id=%s::uuid
        """,
        (location_id,))
    out = []
    for r in rows:
        expected = _num(r["prev_qty"]) + _num(r["delivered"]) - _num(r["used"])
        var_units = calc.variance(expected, _num(r["recent_qty"]))
        out.append({
            "name": r["name"], "unit": r["unit"],
            "variance_units": round(var_units, 1),
            "variance_dollars": calc.to_dollars(var_units, _num(r["unit_cost"])),
            "period_start": r["prev_at"], "period_end": r["recent_at"],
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
            supplier=%s, storage_area=%s, barcode=%s
        where id=%s::uuid
        """,
        ((form.get("name") or "").strip(), form.get("unit", "each"), _num(form.get("unit_cost")),
         _num(form.get("par_level")), _num(form.get("reorder_point")),
         (form.get("supplier") or "").strip() or None, (form.get("storage_area") or "").strip() or None,
         clean_barcode(form.get("barcode")), ingredient_id))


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


def delete_ingredient(ingredient_id) -> None:
    """Also removes it from every recipe, with its counts and deliveries."""
    db.execute("delete from ingredients where id=%s::uuid", (ingredient_id,))


# ---- menu items ------------------------------------------------------------

def _cents(value) -> int:
    return max(0, int(round(_num(value) * 100)))


def create_menu_item(location_id, form) -> str:
    rows = db.execute(
        "insert into menu_items (location_id, name, price_cents, clover_item_id) "
        "values (%s::uuid, %s, %s, %s) returning id",
        (location_id, (form.get("name") or "").strip(), _cents(form.get("price")),
         (form.get("clover_item_id") or "").strip() or None))
    return rows[0]["id"]


def update_menu_item(menu_item_id, form) -> None:
    db.execute(
        "update menu_items set name=%s, price_cents=%s, clover_item_id=%s, active=%s "
        "where id=%s::uuid",
        ((form.get("name") or "").strip(), _cents(form.get("price")),
         (form.get("clover_item_id") or "").strip() or None, form.get("active") == "on",
         menu_item_id))


def delete_menu_item(menu_item_id) -> None:
    """Removes the item and its recipe. Past sales stay in the sales history."""
    db.execute("delete from menu_items where id=%s::uuid", (menu_item_id,))


# ---- counting from the phone: offline sync, barcodes -------------------------

def gtin_ok(code: str) -> bool:
    """True if this UPC-A/EAN/GTIN's last digit is the right check digit."""
    if not code.isdigit() or len(code) not in (8, 12, 13, 14):
        return False
    body, check = code[:-1], int(code[-1])
    total = sum(int(d) * (3 if i % 2 == 0 else 1) for i, d in enumerate(reversed(body)))
    return (10 - total % 10) % 10 == check


def expand_upce(code: str) -> Optional[str]:
    """The short 8-digit UPC-E on small packages (a Diet Coke can is 04965802)
    written out as its full 12-digit UPC-A (049000006582)."""
    if len(code) != 8 or not code.isdigit() or code[0] not in "01":
        return None
    ns, d, chk = code[0], code[1:7], code[7]
    last = d[5]
    if last in "012":
        body = d[0] + d[1] + last + "0000" + d[2] + d[3] + d[4]
    elif last == "3":
        body = d[0] + d[1] + d[2] + "00000" + d[3] + d[4]
    elif last == "4":
        body = d[0] + d[1] + d[2] + d[3] + "00000" + d[4]
    else:
        body = d[0] + d[1] + d[2] + d[3] + d[4] + "0000" + last
    full = ns + body + chk
    return full if gtin_ok(full) else None


def clean_barcode(value) -> Optional[str]:
    """One spelling per product. The same can can come back as an 8-digit UPC-E,
    a 12-digit UPC-A, or a 13/14-digit EAN/GTIN with extra leading zeros; keep
    the 12-digit UPC-A form. (Same rule as canon() in count.js.)"""
    code = "".join(ch for ch in str(value or "") if ch.isalnum())[:64]
    if code.isdigit():
        code = expand_upce(code) or code
        while len(code) > 12 and code.startswith("0"):
            code = code[1:]
    return code or None


def find_by_barcode(location_id, code):
    code = clean_barcode(code)
    if not code:
        return None
    rows = db.query("select id, name, unit from ingredients where location_id=%s::uuid and barcode=%s",
                    (location_id, code))
    return rows[0] if rows else None


def set_barcode(ingredient_id, code) -> None:
    """Link a barcode to one ingredient (and unlink it from any other)."""
    code = clean_barcode(code)
    db.execute("update ingredients set barcode=null where barcode=%s and id <> %s::uuid", (code, ingredient_id))
    db.execute("update ingredients set barcode=%s where id=%s::uuid", (code, ingredient_id))


def add_scanned_item(location_id, name, unit, storage_area, code) -> dict:
    """From the count screen: something that isn't on the list yet, from a scanned
    barcode or a shelf photo (no barcode). If an item with this name already
    exists, use it (and link the barcode if there is one); otherwise add the item.
    Returns the item and whether it already existed."""
    code = clean_barcode(code) if code else None
    name = (name or "").strip()[:80]
    area = (storage_area or "").strip()[:60] or None
    linked = find_by_barcode(location_id, code) if code else None
    if linked:
        item = db.query("select id, name, unit, storage_area from ingredients where id=%s::uuid", (linked["id"],))[0]
        return dict(item, existed=True)
    same = db.query("select id, name, unit, storage_area from ingredients "
                    "where location_id=%s::uuid and lower(name)=lower(%s)", (location_id, name))
    if same:
        if code:
            set_barcode(same[0]["id"], code)
        return dict(same[0], existed=True)
    rows = db.execute(
        "insert into ingredients (location_id, name, unit, unit_cost, par_level, reorder_point, storage_area, barcode) "
        "values (%s::uuid, %s, %s, 0, 0, 0, %s, %s) returning id, name, unit, storage_area",
        (location_id, name, unit, area, code))
    return dict(rows[0], existed=False)


def record_count_list(items, counted_by, counted_at=None) -> int:
    """Counts sent from a phone, possibly made earlier while offline."""
    n = 0
    for it in items or []:
        if not isinstance(it, dict) or not it.get("ingredient_id"):
            continue
        qty = it.get("qty")
        if qty in (None, ""):
            continue
        db.execute(
            "insert into stock_counts (ingredient_id, counted_qty, counted_by, counted_at) "
            "values (%s::uuid, %s, %s::uuid, coalesce(%s, now()))",
            (str(it["ingredient_id"]), _num(qty), counted_by, counted_at))
        n += 1
    return n
