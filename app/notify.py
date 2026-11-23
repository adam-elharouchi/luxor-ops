"""Tell people something happened: by email, and by phone alert for anyone who
installed the app and allowed alerts (see push.py).

Sending runs in the background so a page never waits on the mail server, and
a failure to notify never breaks what the person was doing.
"""
from __future__ import annotations

import logging
import threading

from flask import current_app, has_request_context, request

from . import db, mail

log = logging.getLogger(__name__)


def _recipients(employee_ids) -> list:
    ids = [str(i) for i in employee_ids if i]
    if not ids:
        return []
    return db.query("select id, name, email from employees where active and id = any(%s::uuid[])", (ids,))


def _deliver(app, people, subject, body, path, base):
    with app.app_context():
        link = f"{base}{path}" if (base and path) else ""
        for p in people:
            first = (p["name"] or "").split()[0] if p["name"] else "there"
            text = f"Hi {first},\n\n{body}\n" + (f"\n{link}\n" if link else "") + "\n- Luxor Cafe"
            try:
                if mail.is_configured() and p["email"]:
                    mail.send(p["email"], subject, text)
            except Exception as e:                       # never let one person break the rest
                log.warning("email to %s failed: %s", p["id"], type(e).__name__)
            try:
                from . import push
                push.send(p["id"], subject, body, path or "/")
            except Exception as e:
                log.warning("push to %s failed: %s", p["id"], type(e).__name__)


def send(employee_ids, subject: str, body: str, path: str = "/") -> None:
    """Notify these people. Returns at once; delivery happens in the background."""
    try:
        people = _recipients(employee_ids)
    except Exception:
        log.warning("could not look up notification recipients")
        return
    if not people:
        return
    app = current_app._get_current_object()
    base = request.url_root.rstrip("/") if has_request_context() else (app.config.get("PUBLIC_URL") or "").rstrip("/")
    if app.config.get("TESTING"):
        app.extensions.setdefault("sent_notifications", []).append(
            {"to": [str(p["id"]) for p in people], "subject": subject, "body": body, "path": path})
        return
    threading.Thread(target=_deliver, args=(app, people, subject, body, path, base), daemon=True).start()


def owners_and_managers() -> list:
    rows = db.query("select id from employees where active and role in ('owner', 'manager')")
    return [r["id"] for r in rows]
