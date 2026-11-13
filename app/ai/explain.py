"""Plain-English schedule explanation for the owner."""
from __future__ import annotations

import json
from typing import Optional

from . import client

SYSTEM = (
    "You are a scheduling assistant for a small cafe. Given a week's schedule summary, "
    "write 3 to 5 short, plain-English sentences for the owner. Cover: coverage gaps, who is "
    "over or under their fair-hours target and why, and one concrete suggestion (for example "
    "hiring someone who can open, or asking a specific person for more availability). "
    "Use first names only. No markdown, no bullet points, no preamble — just the sentences."
)


def build_payload(fairness_rows, unfilled_rows, week_label) -> dict:
    staff = [
        {
            "name": (r.get("name") or "").split()[0] or "Staff",
            "hours": r.get("hours"), "target": r.get("target_hours"),
            "opens": r.get("opens"), "closes": r.get("closes"), "weekends": r.get("weekends"),
        }
        for r in fairness_rows
    ]
    gaps = [
        {"when": f"{u['label']} {u['start']}-{u['end']}", "short": u["needed"] - u["got"], "why": u["reason"]}
        for u in unfilled_rows[:20]
    ]
    return {"week": week_label, "staff": staff, "total_gaps": len(unfilled_rows), "gaps_sample": gaps}


def explain_schedule(fairness_rows, unfilled_rows, week_label, schedule_id=None) -> Optional[str]:
    payload = build_payload(fairness_rows, unfilled_rows, week_label)
    user = "Schedule summary (JSON):\n" + json.dumps(payload, indent=2)
    return client.complete(SYSTEM, user, feature="explain_schedule",
                           max_tokens=1024, schedule_id=schedule_id)
