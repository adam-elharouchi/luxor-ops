"""Count from a photo: the model looks at a shelf photo and estimates how much
of each known ingredient it can see, and counts things that aren't on the list
so they can be added. These are suggestions for the person
counting to check; nothing is saved until they submit the count."""
from __future__ import annotations

import json
from typing import Optional

from . import client

SYSTEM = (
    "You help a cafe worker count stock from a photo of a shelf, fridge or storeroom. "
    "You are given the cafe's ingredient list with the unit each is counted in. "
    "Only report ingredients you can actually see in the photo; never guess at ones you can't see. "
    "Estimate the quantity in the ingredient's own unit (for 'each', count the items; for 'oz' or 'g', "
    "estimate from visible package sizes, and say what you assumed). "
    'Return ONLY JSON: {"items": [{"name": "<exact name from the list>", "qty": <number>, '
    '"confidence": "high" | "medium" | "low", "note": "<short, e.g. 3 gallon jugs of 128 oz>"}], '
    '"unrecognised": [{"name": "<short name for something you see that is NOT on the list, e.g. Coke 12 oz can>", '
    '"qty": <how many you can count>, "unit": "each" | "oz" | "g", "note": "<short>"}]}. '
    "Count things that aren't on the list too, so the worker can add them. No markdown."
)


def build_prompt(ingredients: list) -> str:
    lines = [f"- {i['name']} (counted in {i['unit']})" for i in ingredients]
    return "Ingredient list:\n" + "\n".join(lines) + "\n\nWhat can you see in this photo, and how much?"


def parse(text: Optional[str], ingredients: list) -> Optional[dict]:
    if not text:
        return None
    try:
        data = json.loads(text[text.index("{"):text.rindex("}") + 1])
    except (ValueError, json.JSONDecodeError):
        return None
    by_name = {i["name"].lower(): i for i in ingredients}
    items, unrec = [], []
    for it in data.get("items") or []:
        if not isinstance(it, dict):
            continue
        ing = by_name.get(str(it.get("name", "")).strip().lower())
        try:
            qty = round(float(it.get("qty")), 1)
        except (TypeError, ValueError):
            continue
        if qty < 0:
            continue
        if not ing:                         # named something that isn't on the list: offer to add it
            unrec.append(_unlisted(it))
            continue
        items.append({"ingredient_id": str(ing["id"]), "name": ing["name"], "unit": ing["unit"], "qty": qty,
                      "confidence": it.get("confidence") if it.get("confidence") in ("high", "medium", "low") else "low",
                      "note": str(it.get("note") or "")[:120]})
    for u in data.get("unrecognised") or []:
        u = _unlisted(u if isinstance(u, dict) else {"name": u})
        if u["name"] and u["name"].lower() not in by_name:
            unrec.append(u)
    seen, out = set(), []
    for u in unrec:
        if u["name"] and u["name"].lower() not in seen:
            seen.add(u["name"].lower()); out.append(u)
    return {"items": items, "unrecognised": out[:8]}


def _unlisted(it: dict) -> dict:
    """Something in the photo that isn't on the stock list, with a count if the model gave one."""
    try:
        qty = round(float(it.get("qty")), 1)
        qty = qty if qty >= 0 else None
    except (TypeError, ValueError):
        qty = None
    unit = it.get("unit") if it.get("unit") in ("each", "oz", "g") else "each"
    return {"name": str(it.get("name") or "").strip()[:60], "qty": qty, "unit": unit,
            "note": str(it.get("note") or "")[:120]}


def estimate(image: bytes, mime: str, ingredients: list, employee_id=None) -> Optional[dict]:
    text = client.complete_with_image(SYSTEM, build_prompt(ingredients), image, mime,
                                      feature="shelf_photo", max_tokens=1500, employee_id=employee_id)
    return parse(text, ingredients)
