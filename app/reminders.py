"""Timed reminders, checked every few minutes inside the app.

Availability deadline: a day before, and again three hours before, people on
the schedule who haven't given their availability for next week get a nudge.
Each reminder is recorded in notification_log first, so it goes out once even
if several app processes run the check at the same moment.
"""
from __future__ import annotations

import logging
import os
import threading
import time
from datetime import datetime, timedelta, timezone
from typing import Optional
from zoneinfo import ZoneInfo

from . import db

log = logging.getLogger(__name__)
CHECK_EVERY_SECONDS = 600
REMINDERS = [("avail_24h", timedelta(hours=24)), ("avail_3h", timedelta(hours=3))]


def deadline_for_week(week_start, dow: int, at, tz) -> datetime:
    """The deadline for giving availability for the week starting week_start:
    that weekday and time in the week before."""
    day = week_start - timedelta(days=7) + timedelta(days=dow)
    return datetime.combine(day, at, tzinfo=tz)


def upcoming(now: datetime, settings: dict, tz) -> Optional[tuple]:
    """(week_start, deadline) for the next deadline still ahead, or None."""
    if settings.get("submission_deadline_dow") is None or not settings.get("submission_deadline_time"):
        return None
    local = now.astimezone(tz).date()
    monday = local - timedelta(days=local.weekday())
    for week in (monday + timedelta(days=7), monday + timedelta(days=14)):
        dl = deadline_for_week(week, int(settings["submission_deadline_dow"]), settings["submission_deadline_time"], tz)
        if dl > now:
            return week, dl
    return None


def missing_people(week_start) -> list:
    return db.query(
        """
        select e.id, e.name from employees e
        where e.active and e.role in ('staff', 'manager')
          and not exists (select 1 from availability_sets a where a.employee_id = e.id and a.status = 'active'
                          and a.effective_from <= %s and a.effective_to >= %s)
        """, (week_start, week_start))


def claim(kind: str, ref: str, employee_id) -> bool:
    """Record that this reminder is going out. False if it already went."""
    rows = db.execute("insert into notification_log (kind, ref, employee_id) values (%s, %s, %s::uuid) "
                      "on conflict do nothing returning kind", (kind, ref, str(employee_id)))
    return bool(rows)


def run_once(now: Optional[datetime] = None) -> int:
    """Send whatever reminders are due. Returns how many people were reminded."""
    from . import notify
    from .people.service import default_location_id
    from .settings import service as settings_service
    now = now or datetime.now(timezone.utc)
    loc = default_location_id()
    tzname = (db.query("select timezone from locations where id=%s::uuid", (loc,)) or [{}])[0].get("timezone")
    tz = ZoneInfo(tzname or "America/New_York")
    nxt = upcoming(now, settings_service.get_app_settings(loc), tz)
    if not nxt:
        return 0
    week, deadline = nxt
    left = deadline - now
    sent = 0
    for kind, before in REMINDERS:
        if left > before:
            continue
        people = [p for p in missing_people(week) if claim(kind, week.isoformat(), p["id"])]
        if people:
            when = deadline.astimezone(tz)
            notify.send([p["id"] for p in people], "Reminder: your availability for next week",
                        f"Please give your availability for the week of {week.strftime('%B')} {week.day} "
                        f"by {when.strftime('%A')} at {when.strftime('%-I:%M %p')}. It takes a minute.",
                        "/my/availability")
            sent += len(people)
    return sent


_started = False


def start(app) -> None:
    """Start the background check in this process (once)."""
    global _started
    if _started or app.config.get("TESTING") or os.environ.get("DISABLE_REMINDERS"):
        return
    _started = True

    def loop():
        time.sleep(30)
        while True:
            try:
                with app.app_context():
                    n = run_once()
                    if n:
                        log.info("sent %d availability reminder(s)", n)
            except Exception as e:  # noqa: BLE001 — never let the timer die
                log.warning("reminder check failed: %s", type(e).__name__)
            time.sleep(CHECK_EVERY_SECONDS)

    threading.Thread(target=loop, daemon=True, name="reminders").start()
