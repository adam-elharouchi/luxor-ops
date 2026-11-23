"""Phone alerts (web push) for people who installed the app and allowed
notifications. On iPhone this needs the home-screen app (iOS 16.4+).

The signing key pair is made by the app the first time it's needed and kept in
the database, so there's nothing to set up by hand. VAPID_PRIVATE_KEY and
VAPID_PUBLIC_KEY in the environment override it if ever set.
"""
from __future__ import annotations

import base64
import json
import logging
from typing import Optional

from flask import current_app, has_request_context, request

from . import db

log = logging.getLogger(__name__)


def _b64(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def _generate() -> tuple:
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    key = ec.generate_private_key(ec.SECP256R1())
    private = _b64(key.private_numbers().private_value.to_bytes(32, "big"))
    public = _b64(key.public_key().public_bytes(serialization.Encoding.X962,
                                                serialization.PublicFormat.UncompressedPoint))
    return private, public


def keys() -> tuple:
    """(private, public), base64url."""
    cfg = current_app.config
    if cfg.get("VAPID_PRIVATE_KEY") and cfg.get("VAPID_PUBLIC_KEY"):
        return cfg["VAPID_PRIVATE_KEY"], cfg["VAPID_PUBLIC_KEY"]
    rows = {r["name"]: r["value"] for r in db.query(
        "select name, value from app_keys where name in ('vapid_private', 'vapid_public')")}
    if len(rows) == 2:
        return rows["vapid_private"], rows["vapid_public"]
    private, public = _generate()
    db.execute("insert into app_keys (name, value) values ('vapid_private', %s), ('vapid_public', %s) "
               "on conflict (name) do nothing", (private, public))
    rows = {r["name"]: r["value"] for r in db.query(
        "select name, value from app_keys where name in ('vapid_private', 'vapid_public')")}
    return rows["vapid_private"], rows["vapid_public"]


def public_key() -> str:
    return keys()[1]


def subscribe(employee_id, sub: dict, user_agent: str = "") -> bool:
    try:
        endpoint = sub["endpoint"]
        p256dh, auth = sub["keys"]["p256dh"], sub["keys"]["auth"]
    except (KeyError, TypeError):
        return False
    if not str(endpoint).startswith("https://"):
        return False
    db.execute(
        """
        insert into push_subscriptions (employee_id, endpoint, p256dh, auth, user_agent)
        values (%s::uuid, %s, %s, %s, %s)
        on conflict (endpoint) do update set employee_id=excluded.employee_id,
            p256dh=excluded.p256dh, auth=excluded.auth, user_agent=excluded.user_agent
        """, (str(employee_id), endpoint, p256dh, auth, (user_agent or "")[:200]))
    return True


def unsubscribe(endpoint: str) -> None:
    db.execute("delete from push_subscriptions where endpoint=%s", (endpoint,))


def has_subscription(employee_id) -> bool:
    return bool(db.query("select 1 from push_subscriptions where employee_id=%s::uuid limit 1", (str(employee_id),)))


def _subject() -> str:
    base = request.url_root if has_request_context() else (current_app.config.get("PUBLIC_URL") or "")
    return base.rstrip("/") or "https://luxor-ops-sopv.onrender.com"


def send(employee_id, title: str, body: str, path: str = "/") -> int:
    """Alert every phone this person turned alerts on for. Returns how many got it."""
    subs = db.query("select id, endpoint, p256dh, auth from push_subscriptions where employee_id=%s::uuid",
                    (str(employee_id),))
    if not subs:
        return 0
    from pywebpush import WebPushException, webpush
    private, _ = keys()
    payload = json.dumps({"title": title, "body": body[:240], "url": path or "/"})
    sent = 0
    for s in subs:
        try:
            webpush({"endpoint": s["endpoint"], "keys": {"p256dh": s["p256dh"], "auth": s["auth"]}},
                    payload, vapid_private_key=private, vapid_claims={"sub": _subject()}, timeout=10)
            db.execute("update push_subscriptions set last_ok_at=now() where id=%s", (s["id"],))
            sent += 1
        except WebPushException as e:
            status = getattr(getattr(e, "response", None), "status_code", None)
            if status in (404, 410):            # the phone turned alerts off or the app was removed
                db.execute("delete from push_subscriptions where id=%s", (s["id"],))
            else:
                log.warning("push failed (%s)", status)
        except Exception as e:  # noqa: BLE001
            log.warning("push failed: %s", type(e).__name__)
    return sent
