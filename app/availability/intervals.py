"""Pure time-interval helpers. No Flask or DB imports, so they're easy to test
and reuse (the scheduling engine in Phase 3 leans on the same ideas).

Times are handled as minutes-since-midnight integers internally.
"""
from __future__ import annotations

from datetime import time


def time_to_min(t) -> int:
    """Accept a datetime.time or 'HH:MM' string -> minutes since midnight."""
    if isinstance(t, str):
        parts = t.split(":")
        return int(parts[0]) * 60 + int(parts[1])
    return t.hour * 60 + t.minute


def min_to_time(m: int) -> time:
    m = max(0, min(23 * 60 + 59, int(m)))
    return time(m // 60, m % 60)


def subtract_intervals(windows, blocked):
    """Return `windows` minus `blocked`. Both are lists of (start_min, end_min).
    Result is the parts of windows not covered by any blocked interval."""
    result = []
    for ws, we in windows:
        segments = [(ws, we)]
        for bs, be in blocked:
            nxt = []
            for ss, se in segments:
                if be <= ss or bs >= se:  # no overlap
                    nxt.append((ss, se))
                    continue
                if ss < bs:
                    nxt.append((ss, bs))
                if be < se:
                    nxt.append((be, se))
            segments = nxt
        result.extend((s, e) for s, e in segments if e > s)
    return result


def compress_slots(slot_prefs: dict, slot_minutes: int, base_min: int):
    """Merge consecutive painted slots with the same preference into blocks.

    slot_prefs: {slot_index: 'available'|'preferred'}
    Returns a list of (start_min, end_min, preference).
    """
    blocks = []
    for idx in sorted(slot_prefs):
        pref = slot_prefs[idx]
        start = base_min + idx * slot_minutes
        end = start + slot_minutes
        if blocks and blocks[-1][2] == pref and blocks[-1][1] == start:
            blocks[-1] = (blocks[-1][0], end, pref)
        else:
            blocks.append((start, end, pref))
    return blocks
