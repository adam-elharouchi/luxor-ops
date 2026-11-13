from __future__ import annotations

import functools

from flask import abort, redirect, request, url_for

from .session import current_user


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
        if user.get("role") != "owner":
            abort(403)
        return view(*args, **kwargs)

    return wrapped
