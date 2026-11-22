from __future__ import annotations

import hmac
import secrets
from typing import Optional

from flask import abort, current_app, flash, redirect, render_template, request, session, url_for

from . import accounts, bp, google, links, service
from .. import db, mail
from .decorators import admin_required
from .session import (current_user, impersonator, login_user, logout_user,
                      start_impersonation, stop_impersonation)

REMOVED_MESSAGE = "Your access to Luxor Ops was removed. Ask the owner if that's a mistake."
BAD_LINK_MESSAGE = "That link is invalid, expired or already used. Ask for a new one."
WRONG_PASSWORD_MESSAGE = "That email and password don't match. Try again, or use Forgot password."


def dev_auth_enabled() -> bool:
    """The pick-a-name login. Never in production: anyone with the link could
    sign in as anyone."""
    return current_app.config.get("ENV") != "production"


def email_auth_ready() -> bool:
    """Password-reset emails work when an email sender is set up. Outside
    production the link is written to the server log instead."""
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
        google_ready=google.is_configured(),
        dev_ready=dev_ready,
        candidates=service.login_candidates() if dev_ready else [],
        next_target=request.values.get("next", ""),
        email=request.form.get("email", ""),
    )
    ctx.update(extra)
    return render_template("auth/login.html", **ctx)


def _deliver(to: str, subject: str, body: str, url: str) -> None:
    if mail.is_configured():
        mail.send(to, subject, body)
    else:
        current_app.logger.warning("No email sender configured; link for %s: %s", to, url)


@bp.route("/login", methods=["GET", "POST"])
def login():
    if current_user() is not None:
        return redirect(url_for("main.index"))
    if request.method == "GET":
        return _page()

    if dev_auth_enabled() and request.form.get("dev_employee_id"):
        emp = _lookup_candidate(request.form["dev_employee_id"])
        if emp:
            login_user(emp)
            return redirect(_safe_next(request.form.get("next", "")))
        flash("That employee no longer exists.", "error")
        return _page()

    email = accounts.clean_email(request.form.get("email"))
    password = request.form.get("password", "")
    if not email or not password:
        flash("Enter your email and password.", "error")
        return _page()
    emp, reason = accounts.check_login(email, password)
    if emp:
        login_user(emp)
        return redirect(_safe_next(request.form.get("next", "")))
    if reason == "locked":
        flash(f"Too many tries. Wait {accounts.FAILURE_WINDOW_MINUTES} minutes, or reset your password.", "error")
    elif reason == "removed":
        flash(REMOVED_MESSAGE, "error")
    else:
        flash(WRONG_PASSWORD_MESSAGE, "error")
    return _page()


@bp.route("/signup", methods=["GET", "POST"])
def signup():
    if current_user() is not None:
        return redirect(url_for("main.index"))
    ctx = dict(google_ready=google.is_configured(), name=request.form.get("name", ""),
               email=request.form.get("email", ""), min_password=accounts.MIN_PASSWORD)
    if request.method == "GET":
        return render_template("auth/signup.html", **ctx)

    email = accounts.clean_email(request.form.get("email"))
    name = request.form.get("name", "")
    password = request.form.get("password", "")
    problem = None
    if "@" not in email or "." not in email.split("@")[-1]:
        problem = "Enter a valid email address."
    elif not " ".join(name.split()):
        problem = "Enter your name."
    else:
        problem = accounts.password_problem(password)
        if password != request.form.get("password2", ""):
            problem = problem or "The two passwords don't match."
    if not problem:
        existing = accounts.find_any(email)
        if existing and not existing["active"]:
            problem = REMOVED_MESSAGE
        elif existing:
            problem = "There's already an account for that email. Sign in, or use Forgot password."
    if problem:
        flash(problem, "error")
        return render_template("auth/signup.html", **ctx)
    login_user(accounts.create_staff(email, name, password))
    flash("Welcome to Luxor Ops. The owner will set your position and hours.", "info")
    return redirect(url_for("main.index"))


@bp.route("/forgot", methods=["GET", "POST"])
def forgot():
    """Email a link to set a new password. Same answer whether or not the email
    has an account."""
    ready = email_auth_ready()
    if request.method == "POST" and ready:
        email = accounts.clean_email(request.form.get("email"))
        existing = accounts.find_any(email) if "@" in email else None
        if existing and existing["active"]:
            token = links.issue(existing["id"])
            if token:
                url = url_for("auth.verify", t=token, _external=True)
                first = (existing["name"] or "").split()[0] or "there"
                body = (f"Hi {first},\n\nTap this link to set a new Luxor Ops password:\n{url}\n\n"
                        f"It works once and expires in {links.TOKEN_TTL_MINUTES} minutes. If you "
                        "didn't ask for it, you can ignore this email.\n\n- Luxor Cafe")
                _deliver(existing["email"], "Set your Luxor Ops password", body, url)
        return render_template("auth/forgot.html", sent=True, email=email, ready=ready,
                               ttl=links.TOKEN_TTL_MINUTES)
    return render_template("auth/forgot.html", sent=False, ready=ready, ttl=links.TOKEN_TTL_MINUTES)


@bp.route("/auth/verify", methods=["GET", "POST"])
def verify():
    """A password-reset link. GET shows the form; only the POST uses the link
    up, so email apps that open links to scan them can't spend it."""
    token = request.values.get("t", "")
    info = links.peek(token)
    if not info or not info["employee"]:
        flash(BAD_LINK_MESSAGE, "error")
        return redirect(url_for("auth.forgot"))
    ctx = dict(token=token, name=info["employee"]["name"], min_password=accounts.MIN_PASSWORD)
    if request.method == "GET":
        return render_template("auth/verify.html", **ctx)

    password = request.form.get("password", "")
    problem = accounts.password_problem(password)
    if not problem and password != request.form.get("password2", ""):
        problem = "The two passwords don't match."
    if problem:
        flash(problem, "error")
        return render_template("auth/verify.html", **ctx)
    info = links.consume(token)
    if not info or not info["employee"]:
        flash(BAD_LINK_MESSAGE, "error")
        return redirect(url_for("auth.forgot"))
    accounts.set_password(info["employee"]["id"], password)
    login_user(info["employee"])
    flash("Password saved. You're signed in.", "info")
    return redirect(url_for("main.index"))


@bp.route("/auth/google")
def google_start():
    if not google.is_configured():
        abort(404)
    state = secrets.token_urlsafe(24)
    session["google_state"] = state
    return redirect(google.authorize_url(url_for("auth.google_callback", _external=True), state))


@bp.route("/auth/google/callback")
def google_callback():
    expected = session.pop("google_state", "")
    got = request.args.get("state", "")
    if not google.is_configured() or not expected or not hmac.compare_digest(expected, got):
        flash("Google sign-in didn't complete. Please try again.", "error")
        return redirect(url_for("auth.login"))
    if request.args.get("error") or not request.args.get("code"):
        flash("Google sign-in was cancelled.", "error")
        return redirect(url_for("auth.login"))

    who = google.identity(request.args["code"], url_for("auth.google_callback", _external=True))
    if not who:
        flash("Google didn't confirm a verified email. Try again, or use the email link.", "error")
        return redirect(url_for("auth.login"))
    existing = accounts.find_any(who["email"])
    if existing and not existing["active"]:
        flash(REMOVED_MESSAGE, "error")
        return redirect(url_for("auth.login"))
    login_user(existing or accounts.create_staff(who["email"], who["name"]))
    return redirect(url_for("main.index"))


@bp.route("/logout", methods=["POST"])
def logout():
    logout_user()
    flash("Signed out.", "info")
    return redirect(url_for("auth.login"))


# ---- super-admin: view the app as anyone ------------------------------------

@bp.route("/admin/view-as")
@admin_required
def view_as_page():
    people_rows = db.query(
        "select id, name, email, role from employees where active and role <> 'admin' "
        "order by case role when 'owner' then 0 else 1 end, name")
    return render_template("auth/view_as.html", people=people_rows)


@bp.route("/admin/view-as", methods=["POST"])
@admin_required
def view_as_start():
    rows = db.query("select id, name, email, role from employees where id = %s::uuid "
                    "and active and role <> 'admin'", (request.form.get("employee_id", ""),))
    if not rows:
        flash("That person isn't on the active team.", "error")
        return redirect(url_for("auth.view_as_page"))
    start_impersonation(rows[0])
    return redirect(url_for("main.index"))


@bp.route("/admin/stop", methods=["POST"])
def view_as_stop():
    """Reachable while viewing as someone, whatever their role."""
    if impersonator() is None:
        return redirect(url_for("main.index"))
    stop_impersonation()
    flash("Back to your admin account.", "info")
    return redirect(url_for("auth.view_as_page"))
