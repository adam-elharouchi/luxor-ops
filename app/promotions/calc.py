"""Pure logic for the promotion suggester: no database, no AI.

The numbers decide *where* a promotion would help (a quiet stretch of the day,
the quietest day, an item that is losing momentum); the AI only words the post.
An item is never suggested unless every ingredient it needs is comfortably in
stock, so the cafe is not asked to promote something it is about to run out of.
"""
from __future__ import annotations

from typing import Optional

DAY_NAMES = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
WEEKDAYS = range(5)
BLOCK_HOURS = 3          # length of the "quiet stretch" we look for
MIN_ITEM_SALES = 50      # ignore items too small to read a trend from
MAX_HELD_BACK = 3        # the page lists at most this many held-back items
ASSUMED_LIFT = 0.20      # stated assumption behind the "what it could be worth" line


def hour_label(h: int) -> str:
    suffix = "am" if h < 12 else "pm"
    return f"{h % 12 or 12}{suffix}"


def quietest_block(avg_orders: dict, days, length: int = BLOCK_HOURS) -> Optional[dict]:
    """avg_orders: {(day, hour): average orders in that hour}. Returns the
    `length`-hour block with the fewest orders per hour, averaged over `days`,
    considering only hours when the cafe is open on every one of those days."""
    days = list(days)
    hours = sorted({h for (d, h) in avg_orders if d in days})
    open_hours = [h for h in hours if all(avg_orders.get((d, h), 0) > 0 for d in days)]
    if len(open_hours) < length:
        return None

    def per_hour(h):
        return sum(avg_orders[(d, h)] for d in days) / len(days)

    best = None
    for i in range(len(open_hours) - length + 1):
        block = open_hours[i:i + length]
        if block[-1] - block[0] != length - 1:      # must be consecutive hours
            continue
        avg = sum(per_hour(h) for h in block) / length
        if best is None or avg < best["avg_per_hour"]:
            best = {"start": block[0], "end": block[-1] + 1, "avg_per_hour": avg}
    if best is None:
        return None
    best["day_avg_per_hour"] = sum(per_hour(h) for h in open_hours) / len(open_hours)
    best["peak_per_hour"] = max(per_hour(h) for h in open_hours)
    return best


def quietest_day(avg_orders: dict, open_hours: Optional[dict] = None) -> Optional[dict]:
    """The day with the fewest orders per open hour. Comparing per hour, not per
    day, keeps a day with shorter hours (Sunday) from looking quieter than it is.
    `open_hours`: {day: hours open}; without it, hours with any orders count."""
    totals, hours = {}, {}
    for (d, _h), n in avg_orders.items():
        totals[d] = totals.get(d, 0) + n
        if n > 0:
            hours[d] = hours.get(d, 0) + 1
    if open_hours:
        hours.update({d: h for d, h in open_hours.items() if h})
    rate = {d: totals[d] / hours[d] for d in totals if totals[d] > 0 and hours.get(d)}
    if len(rate) < 2:
        return None
    day = min(rate, key=rate.get)
    others = [r for d, r in rate.items() if d != day]
    return {"day": day, "per_hour": rate[day], "other_days_per_hour": sum(others) / len(others),
            "orders": totals[day]}


def in_stock(item: dict, ingredient_status: dict) -> bool:
    """True when the item has a recipe and every ingredient is at status 'ok'."""
    names = item.get("ingredients") or []
    return bool(names) and all(ingredient_status.get(n) == "ok" for n in names)


def short_ingredients(item: dict, ingredient_status: dict) -> list:
    return [n for n in item.get("ingredients") or [] if ingredient_status.get(n) != "ok"]


def slipping_items(items: list, recent_days: int, total_days: int) -> list:
    """Items whose share of sales in the last `recent_days` is below what an even
    pace would give, worst first. Each gets `pace` (1.0 = selling at its usual rate)."""
    expected = recent_days / total_days if total_days else 0
    out = []
    for it in items:
        if it["qty"] < MIN_ITEM_SALES or not expected:
            continue
        pace = (it["qty_recent"] / it["qty"]) / expected
        if pace < 0.9:
            out.append({**it, "pace": pace})
    return sorted(out, key=lambda x: x["pace"])


def _worth(extra_orders_per_week: float, avg_ticket: float) -> str:
    return (f"Illustration, not a forecast: a {int(ASSUMED_LIFT * 100)}% lift would be about "
            f"{extra_orders_per_week:.0f} more orders a week, roughly "
            f"${extra_orders_per_week * avg_ticket:,.0f} at the average ticket of ${avg_ticket:.2f}.")


def suggest(avg_orders: dict, items: list, ingredient_status: dict, avg_ticket: float,
            recent_days: int, total_days: int, open_hours: Optional[dict] = None) -> dict:
    """Build the suggestions. `items`: [{name, qty, qty_recent, ingredients}] where
    `ingredients` are the names its recipe uses. Returns {"suggestions": [...],
    "held_back": [...]}; held_back explains items left out because of stock."""
    by_volume = sorted(items, key=lambda x: x["qty"], reverse=True)
    hero = next((it for it in by_volume if in_stock(it, ingredient_status)), None)
    suggestions, held_back = [], []

    block = quietest_block(avg_orders, WEEKDAYS)
    if block and hero and block["avg_per_hour"] < 0.75 * block["day_avg_per_hour"]:
        window = f"{hour_label(block['start'])}–{hour_label(block['end'])}"
        weekly = block["avg_per_hour"] * BLOCK_HOURS * len(WEEKDAYS)
        suggestions.append({
            "id": "quiet-hours",
            "title": f"Weekday {window} special on {hero['name']}",
            "when": f"Monday to Friday, {window}",
            "item": hero["name"],
            "evidence": [
                f"{window} on weekdays averages {block['avg_per_hour']:.1f} orders an hour, against "
                f"{block['day_avg_per_hour']:.1f} across the day and {block['peak_per_hour']:.1f} at the peak.",
                f"{hero['name']} is the best seller and everything it needs is in stock.",
            ],
            "worth": _worth(weekly * ASSUMED_LIFT, avg_ticket),
        })

    day = quietest_day(avg_orders, open_hours)
    if day and hero and day["per_hour"] < 0.92 * day["other_days_per_hour"]:
        name = DAY_NAMES[day["day"]]
        gap = 100 * (1 - day["per_hour"] / day["other_days_per_hour"])
        suggestions.append({
            "id": "quiet-day",
            "title": f"{name} offer to lift the quietest day",
            "when": f"Every {name}",
            "item": hero["name"],
            "evidence": [
                f"{name} averages {day['per_hour']:.1f} orders per open hour, {gap:.0f}% below the "
                f"{day['other_days_per_hour']:.1f} per open hour on the rest of the week.",
                "Compared per open hour, so shorter opening hours don't count against it.",
            ],
            "worth": _worth(day["orders"] * ASSUMED_LIFT, avg_ticket),
        })

    featured = None
    for it in slipping_items(items, recent_days, total_days):
        if in_stock(it, ingredient_status):
            if featured is None:
                featured = it
        else:
            short = short_ingredients(it, ingredient_status)
            if short:
                held_back.append(
                    f"{it['name']} is also selling below its usual rate, but it is not suggested: "
                    f"{', '.join(short)} {'is' if len(short) == 1 else 'are'} running low. Restock first.")
    if featured:
        drop = 100 * (1 - featured["pace"])
        weekly_recent = featured["qty_recent"] / recent_days * 7
        suggestions.append({
            "id": "slipping-item",
            "title": f"Feature {featured['name']} this week",
            "when": "This week",
            "item": featured["name"],
            "evidence": [
                f"{featured['name']} sold {featured['qty_recent']} in the last {recent_days} days, "
                f"{drop:.0f}% below its usual pace.",
                "Every ingredient it needs is in stock, so a push will not cause a stock-out.",
            ],
            "worth": _worth(weekly_recent * ASSUMED_LIFT, avg_ticket),
        })

    return {"suggestions": suggestions, "held_back": held_back[:MAX_HELD_BACK]}
