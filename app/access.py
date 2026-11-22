"""Optional access code in front of the whole site.

The hosted demo signs people in with a pick-a-user list and shows real staff
contact details, so it must not be open to anyone who has the URL. When
DEMO_ACCESS_CODE is set, every page except the health check asks for that code
once per browser; when it is unset (local development) nothing changes.
"""
from __future__ import annotations

import hashlib
import hmac

from flask import current_app, redirect, render_template, request, session, url_for

SESSION_KEY = "access_code_digest"
OPEN_ENDPOINTS = {"access_code", "main.healthz", "static", "main.manifest",
                  "main.service_worker", "main.offline"}


def _digest(code: str) -> str:
    # Stored instead of a plain flag so that changing the code signs everyone out.
    return hashlib.sha256(code.encode()).hexdigest()


def _safe_next(target: str) -> str:
    if target and target.startswith("/") and not target.startswith("//"):
        return target
    return url_for("main.index")


def register_access_gate(app) -> None:
    @app.before_request
    def _require_access_code():
        code = current_app.config.get("DEMO_ACCESS_CODE")
        if not code or request.endpoint in OPEN_ENDPOINTS:
            return None
        if hmac.compare_digest(session.get(SESSION_KEY, ""), _digest(code)):
            return None
        return redirect(url_for("access_code", next=request.path))

    @app.route("/access", methods=["GET", "POST"])
    def access_code():
        code = current_app.config.get("DEMO_ACCESS_CODE")
        target = _safe_next(request.values.get("next", ""))
        if not code:
            return redirect(target)
        wrong = False
        if request.method == "POST":
            if hmac.compare_digest(request.form.get("code", "").strip().encode(), code.encode()):
                session[SESSION_KEY] = _digest(code)
                session.permanent = True
                return redirect(target)
            wrong = True
        return render_template("access.html", next_target=target, wrong=wrong), (403 if wrong else 200)
