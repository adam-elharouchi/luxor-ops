"""Parse a free-text availability note into concrete proposed time-off entries.

Returns None when AI is unavailable or the call/parse fails, [] when there is
nothing to extract, or a list of {start, end, reason} (datetimes). The caller
shows these for confirmation and never saves them automatically.
"""
from __future__ import annotations

import json
from datetime import datetime
from typing import Optional

from . import client

SYSTEM = (
    "You extract time-off exceptions from a cafe worker's free-text availability note. "
    "Return ONLY a JSON array, no prose. Each item is "
    '{"start": "YYYY-MM-DDTHH:MM", "end": "YYYY-MM-DDTHH:MM", "reason": "<short>"}. '
    "Expand recurring phrases (e.g. 'no Tuesdays after 3pm, Dec 8-19') into concrete dated "
    "entries within the given range. Use 24-hour times. If a day is implied with no time, use "
    "00:00 to 23:59. If there is nothing to extract, return []."
)


def parse_note(note: str, semester_start=None, semester_end=None, today=None) -> Optional[list]:
    if not (note or "").strip():
        return []
    ctx = {
        "note": note,
        "today": str(today) if today else None,
        "semester_start": str(semester_start) if semester_start else None,
        "semester_end": str(semester_end) if semester_end else None,
    }
    text = client.complete(SYSTEM, json.dumps(ctx), feature="parse_note", max_tokens=1024)
    if text is None:
        return None
    return _extract(text)


def _extract(text: str) -> Optional[list]:
    try:
        start = text.index("[")
        end = text.rindex("]") + 1
        items = json.loads(text[start:end])
    except (ValueError, json.JSONDecodeError):
        return None
    out = []
    for it in items if isinstance(items, list) else []:
        if not isinstance(it, dict):
            continue
        s, e = _dt(it.get("start")), _dt(it.get("end"))
        if s and e and e > s:
            out.append({"start": s, "end": e, "reason": (it.get("reason") or "")[:200]})
    return out


def _dt(s):
    if not s:
        return None
    for fmt in ("%Y-%m-%dT%H:%M", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%d %H:%M"):
        try:
            return datetime.strptime(s, fmt)
        except (ValueError, TypeError):
            continue
    return None
