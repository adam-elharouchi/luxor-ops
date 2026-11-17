from __future__ import annotations

from flask import flash, render_template, request

from . import bp, service
from ..ai import client as ai_client
from ..ai import promo as ai_promo
from ..auth.decorators import owner_required
from ..people.service import default_location_id


def _page(data, **extra):
    return render_template("promotions/index.html", d=data,
                           ai_configured=ai_client.is_configured(), **extra)


@bp.route("/promotions")
@owner_required
def index():
    return _page(service.suggestions(default_location_id()))


@bp.route("/promotions/draft", methods=["POST"])
@owner_required
def draft():
    """Draft the post for one suggestion and show the page again with it."""
    data = service.suggestions(default_location_id())
    chosen = next((s for s in data["suggestions"] if s["id"] == request.form.get("id")), None)
    offer = request.form.get("offer", "")
    post = ai_promo.draft_post(chosen, offer) if chosen and ai_client.is_configured() else None
    if chosen and post is None:
        flash("Couldn't draft the post just now. The suggestion itself doesn't depend on it; try again.", "error")
    return _page(data, drafted_id=chosen["id"] if chosen else None, post=post, offer=offer)
