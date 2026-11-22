"""Outgoing email over SMTP (any provider: Brevo, Gmail with an app password, ...).

Used for sign-in links now and reminders later. Configured with SMTP_HOST,
SMTP_PORT, SMTP_USERNAME, SMTP_PASSWORD and MAIL_FROM; credentials are never
logged.
"""
from __future__ import annotations

import logging
import smtplib
from email.message import EmailMessage

from flask import current_app

log = logging.getLogger("luxor.mail")


def is_configured() -> bool:
    cfg = current_app.config
    return bool(cfg.get("SMTP_HOST") and cfg.get("MAIL_FROM"))


def send(to: str, subject: str, text: str) -> bool:
    """Send a plain-text email. Returns False (and logs why, without secrets)
    instead of raising."""
    cfg = current_app.config
    msg = EmailMessage()
    msg["From"] = cfg["MAIL_FROM"]
    msg["To"] = to
    msg["Subject"] = subject
    msg.set_content(text)
    port = int(cfg.get("SMTP_PORT") or 587)
    try:
        if port == 465:
            server = smtplib.SMTP_SSL(cfg["SMTP_HOST"], port, timeout=15)
        else:
            server = smtplib.SMTP(cfg["SMTP_HOST"], port, timeout=15)
            server.starttls()
        with server:
            if cfg.get("SMTP_USERNAME"):
                server.login(cfg["SMTP_USERNAME"], cfg.get("SMTP_PASSWORD") or "")
            server.send_message(msg)
        return True
    except Exception as e:  # noqa: BLE001 — email failure must not break the request
        log.warning("email to %s failed: %s", to.split("@")[-1], type(e).__name__)
        return False
