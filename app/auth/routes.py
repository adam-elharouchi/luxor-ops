from __future__ import annotations

from typing import Optional

from flask import current_app, flash, redirect, render_template, request, url_for

from . import bp, links, service
from .. import mail
from .session import current_user, login_user, logout_user

LINK_SENT_MESSAGE = ("If that email belongs to someone on the Luxor team, a sign-in link "
                     "is on its way. It works once, for {minutes} minutes.")


def dev_auth_enabled() -> bool:
    """The pick-a-name login. Never in production: anyone with the link could
    sign in as anyone."""
    return current_app.config.get("ENV") != "production"


def email_auth_ready() -> bool:
    """Email sign-in works when an email sender is set up. Outside production the
    link is written to the server log instead, so it can be tested locally."""
    return mail.is_configured() or current_app.config.get("ENV") != "production"


def _safe_next(target: str) -> str:
    """Only allow local redirect targets (no open redirects)."""
    if target and target.startswith("/") and not target.startswith("//"):
        return target
    return url_for("main.index")


def _lookup_candidate(employee_id: str) -> Optional[dict]:
    for c in service.login_candidates():
        if str(c["id"]) == str(employee_id):
            return c
    return None


def _page(**extra):
    dev_ready = dev_auth_enabled()
    ctx = dict(
        sent=False,
        email_ready=email_auth_ready(),
        dev_ready=dev_ready,
        candidates=service.login_candidates() if dev_ready else [],
        next_target=request.values.get("next", ""),
        ttl=links.TOKEN_TTL_MINUTES,
    )
    ctx.update(extra)
    return render_template("auth/login.html", **ctx)


def _send_link(email: str) -> None:
    """Email a sign-in link if the address belongs to an active employee. Says
    nothing either way, so the form never reveals who works at the cafe."""
    emp = service.get_by_email(email)
    if not emp:
        return
    token = links.issue(emp["id"])
    if not token:
        return  # rate-limited; the generic message still shows
    url = url_for("auth.verify", t=token, _external=True)
    first = (emp["name"] or "").split()[0] or "there"
    body = (f"Hi {first},\n\nTap this link to sign in to Luxor Ops:\n{url}\n\n"
            f"It works once and expires in {links.TOKEN_TTL_MINUTES} minutes. "
            "If you didn't ask for it, you can ignore this email.\n\n- Luxor Cafe")
    if mail.is_configured():
        mail.send(emp["email"], "Your Luxor Ops sign-in link", body)
    else:
        current_app.logger.warning("No email sender configured; sign-in link for %s: %s",
                                   emp["email"], url)


@bp.route("/login", methods=["GET", "POST"])
def login():
    if current_user() is not None:
        return redirect(url_for("main.index"))

    if request.method == "POST":
        if dev_auth_enabled() and request.form.get("dev_employee_id"):
            emp = _lookup_candidate(request.form["dev_employee_id"])
            if emp:
                login_user(emp)
                return redirect(_safe_next(request.form.get("next", "")))
            flash("That employee no longer exists.", "error")
        elif request.form.get("email"):
            if not email_auth_ready():
                flash("Email sign-in isn't set up yet. Ask the owner.", "error")
            else:
                email = request.form["email"].strip().lower()[:254]
                _send_link(email)
                return _page(sent=True, email=email)
        else:
            flash("Enter your email to sign in.", "error")

    return _page()


@bp.route("/auth/verify", methods=["GET", "POST"])
def verify():
    """GET shows a confirm button; only the POST uses the link up. Email apps
    that open links to scan them would otherwise spend the one-time link."""
    token = request.values.get("t", "")
    if request.method == "GET":
        emp = links.peek(token)
        if not emp:
            flash("That sign-in link is invalid, expired or already used. Ask for a new one.", "error")
            return redirect(url_for("auth.login"))
        return render_template("auth/verify.html", token=token, name=emp["name"])

    emp = links.consume(token)
    if not emp:
        flash("That sign-in link is invalid, expired or already used. Ask for a new one.", "error")
        return redirect(url_for("auth.login"))
    login_user(emp)
    return redirect(url_for("main.index"))


@bp.route("/logout", methods=["POST"])
def logout():
    logout_user()
    flash("Signed out.", "info")
    return redirect(url_for("auth.login"))
