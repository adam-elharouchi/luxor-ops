"""DB adapter for the promotion suggester: gathers sales and stock, runs calc."""
from __future__ import annotations

from collections import defaultdict

from .. import db
from ..availability.intervals import time_to_min
from ..inventory import service as inventory
from ..settings import service as settings
from . import calc

RECENT_DAYS = 14


def suggestions(location_id) -> dict:
    orders = db.query(
        "select ordered_at, total_cents from sales_orders where location_id=%s::uuid", (location_id,))
    if not orders:
        return {"empty": True, "suggestions": [], "held_back": [], "top_items": [], "low_stock": []}

    first = min(o["ordered_at"] for o in orders)
    last = max(o["ordered_at"] for o in orders)
    total_days = max(1, (last.date() - first.date()).days + 1)

    counts, dates = defaultdict(int), defaultdict(set)
    for o in orders:
        t = o["ordered_at"]
        counts[(t.weekday(), t.hour)] += 1
        dates[t.weekday()].add(t.date())
    avg_orders = {(d, h): n / len(dates[d]) for (d, h), n in counts.items()}
    avg_ticket = sum(o["total_cents"] for o in orders) / len(orders) / 100.0

    recipe = defaultdict(list)
    for r in db.query(
            "select mi.name as item, i.name as ingredient from recipes r "
            "join menu_items mi on mi.id = r.menu_item_id join ingredients i on i.id = r.ingredient_id "
            "where mi.location_id=%s::uuid", (location_id,)):
        recipe[r["item"]].append(r["ingredient"])
    items = [
        {"name": r["name"], "qty": int(r["qty"]), "qty_recent": int(r["qty_recent"]),
         "ingredients": recipe.get(r["name"], [])}
        for r in db.query(
            """
            select sli.name, sum(sli.quantity) as qty,
                   sum(case when so.ordered_at > %s - make_interval(days => %s)
                            then sli.quantity else 0 end) as qty_recent
            from sales_line_items sli join sales_orders so on so.id = sli.order_id
            where so.location_id=%s::uuid group by sli.name
            """, (last, RECENT_DAYS, location_id))
    ]
    status = {i["name"]: i["status"] for i in inventory.list_ingredients(location_id)}

    open_hours = {h["day_of_week"]: (time_to_min(h["close_time"]) - time_to_min(h["open_time"])) / 60
                  for h in settings.get_operating_hours(location_id) if h["open_time"] and h["close_time"]}
    out = calc.suggest(avg_orders, items, status, avg_ticket, RECENT_DAYS, total_days, open_hours)
    out.update(
        empty=False, total_days=total_days, orders=len(orders), data_through=last,
        avg_ticket=round(avg_ticket, 2),
        top_items=[i["name"] for i in sorted(items, key=lambda x: x["qty"], reverse=True)[:8]],
        low_stock=sorted(n for n, st in status.items() if st in ("reorder", "low")),
    )
    return out
