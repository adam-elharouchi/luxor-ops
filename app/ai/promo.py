"""Wording for a promotion the data has already chosen: a social caption and a
short in-store sign. The AI decides nothing about what to promote."""
from __future__ import annotations

import json
from typing import Optional

from . import client, copy_rules

SYSTEM = (
    "You write marketing copy for Luxor Cafe, a small neighbourhood cafe. You are given one "
    "promotion that has already been decided. Return ONLY a JSON object: "
    '{"caption": "<Instagram caption, at most 45 words, warm and specific, one or two hashtags>", '
    '"sign": "<in-store sign text, at most 12 words>"}. '
    "State the offer exactly as given. If no offer is given, do not invent a price, a discount or "
    "a percentage; describe the item and the time instead. " + copy_rules.RULE +
    " Do not call a time or day quiet, slow or busy. No markdown, no extra keys."
)
RETRY_NOTE = ("Your last draft mentioned sales figures or how busy the cafe is. Rewrite it with none: "
              "only the item, the time and the offer.")


def build_payload(suggestion: dict, offer: str) -> dict:
    # Only the decision goes to the model, never the evidence behind it.
    # The owner-facing title can say "quietest day"; customers never should.
    return {"promotion": f"Special on {suggestion['item']}", "when": suggestion["when"],
            "item": suggestion["item"], "offer": (offer or "").strip()[:200] or None}


def draft_post(suggestion: dict, offer: str = "") -> Optional[dict]:
    """Returns {"caption", "sign"}, or None when AI is unavailable or the reply
    cannot be read."""
    payload = json.dumps(build_payload(suggestion, offer))
    for attempt in range(2):
        user = payload if attempt == 0 else payload + "\n\n" + RETRY_NOTE
        text = client.complete(SYSTEM, user, feature="promo_post", max_tokens=512)
        post = _extract(text) if text is not None else None
        if post is None:
            return None
        if not copy_rules.leaks(post["caption"] + " " + post["sign"]):
            return post
    return None


def _extract(text: str) -> Optional[dict]:
    try:
        data = json.loads(text[text.index("{"):text.rindex("}") + 1])
    except (ValueError, json.JSONDecodeError):
        return None
    if not isinstance(data, dict):
        return None
    caption, sign = data.get("caption"), data.get("sign")
    if not isinstance(caption, str) or not caption.strip():
        return None
    return {"caption": caption.strip(), "sign": sign.strip() if isinstance(sign, str) else ""}
