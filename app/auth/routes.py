from __future__ import annotations

from typing import Optional

from flask import current_app, flash, redirect, render_template, request, url_for

from . import bp, service, supabase_auth
from .session import current_user, login_user, logout_user


def dev_auth_enabled() -> bool:
    """Dev-login is allowed ONLY in development AND when Supabase is not
    configured. It is hard-disabled in production regardless of other settings."""
    if current_app.config.get("ENV") == "production":
        return False
    return not supabase_auth.is_configured()


def _safe_next(target: str) -> str:
    """Only allow local redirect targets (no open redirects)."""
    if target and target.startswith("/") and not target.startswith("//"):
        return target
    return url_for("main.index")


def _candidates(dev_ready: bool) -> list:
    return service.login_candidates() if dev_ready else []


def _lookup_candidate(employee_id: str) -> Optional[dict]:
    for c in service.login_candidates():
        if str(c["id"]) == str(employee_id):
            return c
    return None


@bp.route("/login", methods=["GET", "POST"])
def login():
    if current_user() is not None:
        return redirect(url_for("main.index"))

    supabase_ready = supabase_auth.is_configured()
    dev_ready = dev_auth_enabled()
    next_target = request.values.get("next", "")

    if request.method == "POST":
        if dev_ready and request.form.get("dev_employee_id"):
            emp = _lookup_candidate(request.form["dev_employee_id"])
            if emp:
                login_user(emp)
                return redirect(_safe_next(request.form.get("next", "")))
            flash("That employee no longer exists.", "error")

        elif supabase_ready and request.form.get("email"):
            email = request.form["email"].strip()
            redirect_to = url_for("auth.callback", _external=True)
            if supabase_auth.send_magic_link(email, redirect_to):
                return render_template(
                    "auth/login.html",
                    sent=True,
                    email=email,
                    supabase_ready=supabase_ready,
                    dev_ready=dev_ready,
                    candidates=_candidates(dev_ready),
                    next_target=next_target,
                )
            flash("Could not send the sign-in link. Check the address and retry.", "error")
        else:
            flash("Enter your email to sign in.", "error")

    return render_template(
        "auth/login.html",
        sent=False,
        supabase_ready=supabase_ready,
        dev_ready=dev_ready,
        candidates=_candidates(dev_ready),
        next_target=next_target,
    )


@bp.route("/auth/callback")
def callback():
    token_hash = request.args.get("token_hash", "")
    otp_type = request.args.get("type", "email")
    if not token_hash:
        flash("Invalid sign-in link.", "error")
        return redirect(url_for("auth.login"))

    identity = supabase_auth.verify_token_hash(token_hash, otp_type)
    if not identity:
        flash("That sign-in link is invalid or has expired.", "error")
        return redirect(url_for("auth.login"))

    emp = service.resolve_login(identity["email"], identity["auth_user_id"])
    if not emp:
        flash("No active staff account matches that email. Ask the owner to add you.", "error")
        return redirect(url_for("auth.login"))

    login_user(emp)
    return redirect(url_for("main.index"))


@bp.route("/logout", methods=["POST"])
def logout():
    logout_user()
    flash("Signed out.", "info")
    return redirect(url_for("auth.login"))
