from __future__ import annotations

import functools

from flask import abort, redirect, request, url_for

from .session import OWNER_ROLES, PAY_ROLES, current_user, impersonator


def login_required(view):
    @functools.wraps(view)
    def wrapped(*args, **kwargs):
        if current_user() is None:
            return redirect(url_for("auth.login", next=request.path))
        return view(*args, **kwargs)

    return wrapped


def owner_required(view):
    @functools.wraps(view)
    def wrapped(*args, **kwargs):
        user = current_user()
        if user is None:
            return redirect(url_for("auth.login", next=request.path))
        if user.get("role") not in OWNER_ROLES:
            abort(403)
        return view(*args, **kwargs)

    return wrapped


def pay_required(view):
    """Owner or admin: pages that show or change pay. Managers can't open them."""
    @functools.wraps(view)
    def wrapped(*args, **kwargs):
        user = current_user()
        if user is None:
            return redirect(url_for("auth.login", next=request.path))
        if user.get("role") not in PAY_ROLES:
            abort(403)
        return view(*args, **kwargs)

    return wrapped


def admin_required(view):
    """Only the super-admin, acting as themselves (not while viewing as someone)."""
    @functools.wraps(view)
    def wrapped(*args, **kwargs):
        user = current_user()
        if user is None:
            return redirect(url_for("auth.login", next=request.path))
        if impersonator() is not None or user.get("role") != "admin":
            abort(403)
        return view(*args, **kwargs)

    return wrapped
