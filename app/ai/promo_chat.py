"""Brainstorming chat for promotions. Unlike the data-driven suggestions, this
is open-ended: the owner can ask for any kind of idea. The model is given the
cafe's real numbers and stock as context so it does not invent figures or push
items that are about to run out, but it is free to go beyond them."""
from __future__ import annotations

import json
from typing import Optional

from . import client, copy_rules

MAX_TURNS = 12            # messages of history sent to the model
MAX_CHARS = 1500          # per message

SYSTEM = (
    "You are a marketing brainstorming partner for the owner of Luxor Cafe, a small independent "
    "cafe in Cambridge, Massachusetts. Help the owner come up with and sharpen promotion ideas: "
    "offers, events, seasonal specials, loyalty ideas, partnerships, social posts and in-store "
    "signs. You may suggest ideas that have nothing to do with the sales data.\n"
    "Rules:\n"
    "- You are not given the cafe's sales figures, and you must not quote or invent any: no order "
    "counts, averages, ticket sizes, revenue or percentages. If a number would help, say what the "
    "owner could measure instead.\n"
    "- " + copy_rules.RULE + "\n"
    "- Do not suggest promoting an item that uses an ingredient listed as low on stock, unless you "
    "say it needs restocking first.\n"
    "- Do not claim facts about specific local businesses, events or dates you are not sure of.\n"
    "- Be concise and practical: at most about 150 words. Plain text only: no markdown, no headings, "
    "no bold. Use short lines starting with '- ' for lists.\n"
    "- When asked for post copy, write it ready to paste."
)


def clean_history(messages) -> list:
    """Keep well-formed user/assistant turns, trimmed, most recent last."""
    out = []
    for m in messages if isinstance(messages, list) else []:
        if not isinstance(m, dict) or m.get("role") not in ("user", "assistant"):
            continue
        text = str(m.get("content") or "").strip()[:MAX_CHARS]
        if text:
            out.append({"role": m["role"], "content": text})
    return out[-MAX_TURNS:]


def build_context(data: dict, low_stock: list, top_items: list) -> dict:
    """What the model knows about the cafe: the ideas already on the page, best
    sellers and ingredients that are short. No sales figures: what the model
    never sees, it cannot put in a post."""
    return {
        "ideas_already_on_the_page": [
            {"idea": s["title"], "when": s["when"], "item": s.get("item")}
            for s in data.get("suggestions", [])
        ],
        "best_sellers": top_items,
        "ingredients_low_on_stock": low_stock,
    }


def build_prompt(history: list, context: dict) -> str:
    lines = ["Cafe data (JSON):", json.dumps(context, indent=1), "", "Conversation so far:"]
    for m in history:
        lines.append(("Owner: " if m["role"] == "user" else "You: ") + m["content"])
    lines += ["", "Reply to the owner's last message."]
    return "\n".join(lines)


def reply(history: list, context: dict) -> Optional[str]:
    """The assistant's next message, or None if AI is unavailable or failed."""
    if not history or history[-1]["role"] != "user":
        return None
    return client.complete(SYSTEM, build_prompt(history, context), feature="promo_chat", max_tokens=700)
