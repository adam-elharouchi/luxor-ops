"""Count from a photo: the model looks at a shelf photo and estimates how much
of each known ingredient it can see. These are suggestions for the person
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
    '"unrecognised": ["<things you see that are not on the list>"]}. No markdown.'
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
    items = []
    for it in data.get("items") or []:
        if not isinstance(it, dict):
            continue
        ing = by_name.get(str(it.get("name", "")).strip().lower())
        try:
            qty = round(float(it.get("qty")), 1)
        except (TypeError, ValueError):
            continue
        if ing and qty >= 0:
            items.append({"ingredient_id": str(ing["id"]), "name": ing["name"], "unit": ing["unit"], "qty": qty,
                          "confidence": it.get("confidence") if it.get("confidence") in ("high", "medium", "low") else "low",
                          "note": str(it.get("note") or "")[:120]})
    unrec = [str(u)[:60] for u in (data.get("unrecognised") or []) if u][:8]
    return {"items": items, "unrecognised": unrec}


def estimate(image: bytes, mime: str, ingredients: list, employee_id=None) -> Optional[dict]:
    text = client.complete_with_image(SYSTEM, build_prompt(ingredients), image, mime,
                                      feature="shelf_photo", max_tokens=1500, employee_id=employee_id)
    return parse(text, ingredients)
