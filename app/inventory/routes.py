from __future__ import annotations

from datetime import datetime, timedelta, timezone

from flask import abort, flash, jsonify, redirect, render_template, request, url_for

from . import bp, service
from ..auth.decorators import login_required, owner_required
from ..auth.session import current_user
from ..people.service import default_location_id

UNITS = ["each", "oz", "g"]


# ---- owner: ingredients ----------------------------------------------------

@bp.route("/inventory")
@bp.route("/inventory/ingredients")
@owner_required
def ingredients():
    loc = default_location_id()
    return render_template("inventory/ingredients.html",
                           ingredients=service.list_ingredients(loc), units=UNITS)


@bp.route("/inventory/ingredients", methods=["POST"])
@owner_required
def ingredient_create():
    name = (request.form.get("name") or "").strip()
    if not name:
        flash("Name is required.", "error")
    else:
        try:
            service.create_ingredient(default_location_id(), request.form)
            flash(f"Added {name}.", "info")
        except Exception:
            flash("Could not add — is that name already used?", "error")
    return redirect(url_for("inventory.ingredients"))


@bp.route("/inventory/ingredients/<ingredient_id>/edit")
@owner_required
def ingredient_edit(ingredient_id):
    ing = service.get_ingredient(ingredient_id)
    if not ing:
        abort(404)
    return render_template("inventory/ingredient_edit.html", ing=ing, units=UNITS)


@bp.route("/inventory/ingredients/<ingredient_id>", methods=["POST"])
@owner_required
def ingredient_update(ingredient_id):
    if not service.get_ingredient(ingredient_id):
        abort(404)
    service.update_ingredient(ingredient_id, request.form)
    flash("Saved.", "info")
    return redirect(url_for("inventory.ingredients"))


@bp.route("/inventory/ingredients/<ingredient_id>/delete", methods=["POST"])
@owner_required
def ingredient_delete(ingredient_id):
    ing = service.get_ingredient(ingredient_id)
    if not ing:
        abort(404)
    service.delete_ingredient(ingredient_id)
    flash(f"Deleted {ing['name']}.", "info")
    return redirect(url_for("inventory.ingredients"))


# ---- owner: reorder + variance ---------------------------------------------

@bp.route("/inventory/reorder")
@owner_required
def reorder():
    return render_template("inventory/reorder.html",
                           items=service.reorder_list(default_location_id()))


@bp.route("/inventory/variance")
@owner_required
def variance():
    rows = service.variance_report(default_location_id())
    total = round(sum(r["variance_dollars"] for r in rows), 2)
    return render_template("inventory/variance.html", rows=rows, total=total)


# ---- owner: recipes --------------------------------------------------------

@bp.route("/inventory/recipes")
@owner_required
def recipes():
    return render_template("inventory/recipes.html",
                           menu_items=service.list_menu_items(default_location_id()))


@bp.route("/inventory/recipes", methods=["POST"])
@owner_required
def menu_item_create():
    name = (request.form.get("name") or "").strip()
    if not name:
        flash("Give the item a name.", "error")
        return redirect(url_for("inventory.recipes"))
    try:
        new_id = service.create_menu_item(default_location_id(), request.form)
    except Exception:
        flash("Could not add it. Is that Clover item ID already used by another item?", "error")
        return redirect(url_for("inventory.recipes"))
    flash(f"Added {name}. Now add what goes into it.", "info")
    return redirect(url_for("inventory.recipe_edit", menu_item_id=new_id))


@bp.route("/inventory/recipes/<menu_item_id>/details", methods=["POST"])
@owner_required
def menu_item_update(menu_item_id):
    if not service.get_menu_item(menu_item_id):
        abort(404)
    if not (request.form.get("name") or "").strip():
        flash("The item needs a name.", "error")
    else:
        try:
            service.update_menu_item(menu_item_id, request.form)
            flash("Saved.", "info")
        except Exception:
            flash("Could not save. Is that Clover item ID already used by another item?", "error")
    return redirect(url_for("inventory.recipe_edit", menu_item_id=menu_item_id))


@bp.route("/inventory/recipes/<menu_item_id>/delete", methods=["POST"])
@owner_required
def menu_item_delete(menu_item_id):
    mi = service.get_menu_item(menu_item_id)
    if not mi:
        abort(404)
    service.delete_menu_item(menu_item_id)
    flash(f"Deleted {mi['name']}.", "info")
    return redirect(url_for("inventory.recipes"))


@bp.route("/inventory/recipes/<menu_item_id>")
@owner_required
def recipe_edit(menu_item_id):
    mi = service.get_menu_item(menu_item_id)
    if not mi:
        abort(404)
    return render_template("inventory/recipe_edit.html", mi=mi,
                           lines=service.recipe_for(menu_item_id),
                           ingredients=service.list_ingredients(default_location_id()))


@bp.route("/inventory/recipes/<menu_item_id>/add", methods=["POST"])
@owner_required
def recipe_add(menu_item_id):
    ing = request.form.get("ingredient_id")
    qty = request.form.get("quantity")
    if ing and qty:
        service.add_recipe_line(menu_item_id, ing, qty)
        flash("Recipe updated.", "info")
    return redirect(url_for("inventory.recipe_edit", menu_item_id=menu_item_id))


@bp.route("/inventory/recipes/<menu_item_id>/line/<recipe_id>/delete", methods=["POST"])
@owner_required
def recipe_delete(menu_item_id, recipe_id):
    service.delete_recipe_line(recipe_id)
    flash("Removed.", "info")
    return redirect(url_for("inventory.recipe_edit", menu_item_id=menu_item_id))


# ---- staff + owner: count + delivery ---------------------------------------

@bp.route("/inventory/count")
@login_required
def count():
    loc = default_location_id()
    recorded = request.args.get("recorded", type=int)
    groups = service.ingredients_by_area(loc)
    low = [i["name"] for g in groups for i in g["ingredients"] if i["status"] in ("reorder", "low")] if recorded else []
    return render_template("inventory/count.html", groups=groups, recorded=recorded, low=low)


@bp.route("/inventory/count", methods=["POST"])
@login_required
def count_submit():
    n = service.record_counts(request.form, current_user()["employee_id"])
    flash(f"Recorded {n} count(s)." if n else "No counts entered.", "info")
    low = [i["name"] for i in service.list_ingredients(default_location_id()) if i["status"] in ("reorder", "low")]
    if n and low and current_user()["role"] in ("owner", "admin", "manager"):
        flash(f"{len(low)} item(s) now need reordering: {', '.join(low[:5])}{'…' if len(low) > 5 else ''}. See Reorder.", "info")
    return redirect(url_for("inventory.count"))


@bp.route("/inventory/count/sync", methods=["POST"])
@login_required
def count_sync():
    """Counts a phone saved while it had no signal, sent once it's back online."""
    data = request.get_json(silent=True) or {}
    when = None
    try:
        when = datetime.fromisoformat(str(data.get("counted_at", "")).replace("Z", "+00:00"))
        now = datetime.now(timezone.utc)
        if when.tzinfo is None or when > now or when < now - timedelta(days=7):
            when = None                     # a phone clock that's off: use the time it arrives
    except ValueError:
        when = None
    n = service.record_count_list(data.get("counts"), current_user()["employee_id"], when)
    return jsonify(recorded=n)


@bp.route("/inventory/count/photo", methods=["POST"])
@login_required
def count_photo():
    from ..ai import client as ai_client, shelf
    f = request.files.get("photo")
    if not ai_client.is_configured():
        return jsonify(error="Counting from photos needs the AI key set up."), 503
    if not f or not (f.mimetype or "").startswith("image/"):
        return jsonify(error="Take or choose a photo first."), 400
    image = f.read(8 * 1024 * 1024 + 1)
    if len(image) > 8 * 1024 * 1024:
        return jsonify(error="That photo is too large."), 400
    ingredients = service.list_ingredients(default_location_id())
    result = shelf.estimate(image, f.mimetype, ingredients, current_user()["employee_id"])
    if result is None:
        return jsonify(error="Couldn't read that photo just now. Try again, or count by hand."), 502
    return jsonify(result)


@bp.route("/inventory/barcode/<code>")
@login_required
def barcode_lookup(code):
    ing = service.find_by_barcode(default_location_id(), code)
    if not ing:
        return jsonify(found=False, can_link=current_user()["role"] in ("owner", "admin", "manager")), 404
    return jsonify(found=True, ingredient_id=str(ing["id"]), name=ing["name"], unit=ing["unit"])


@bp.route("/inventory/barcode/photo", methods=["POST"])
@login_required
def barcode_photo():
    """Backup for the live scanner: read the barcode number from a photo."""
    from ..ai import barcode as ai_barcode, client as ai_client
    f = request.files.get("photo")
    if not ai_client.is_configured():
        return jsonify(error="Couldn't read the barcode. Type the number under the bars instead."), 503
    if not f or not (f.mimetype or "").startswith("image/"):
        return jsonify(error="Take a photo of the barcode first."), 400
    image = f.read(8 * 1024 * 1024 + 1)
    if len(image) > 8 * 1024 * 1024:
        return jsonify(error="That photo is too large."), 400
    code = ai_barcode.read(image, f.mimetype, current_user()["employee_id"])
    if not code:
        return jsonify(error="Couldn't read the barcode in that photo. Get closer so the bars fill the "
                             "picture, avoid glare, or type the number under the bars."), 422
    return jsonify(code=service.clean_barcode(code))


@bp.route("/inventory/barcode/new", methods=["POST"])
@login_required
def barcode_new_item():
    """Anyone counting can add an item that isn't on the list yet, from a scan
    (with its barcode) or from a shelf photo (no barcode)."""
    data = request.get_json(silent=True) or {}
    name = (data.get("name") or "").strip()
    code = service.clean_barcode(data.get("barcode")) if data.get("barcode") else None
    if not name:
        return jsonify(error="Give the item a name."), 400
    if data.get("barcode") and not code:
        return jsonify(error="That barcode doesn't look right."), 400
    unit = data.get("unit") if data.get("unit") in UNITS else "each"
    item = service.add_scanned_item(default_location_id(), name, unit, data.get("storage_area"), code)
    return jsonify(id=str(item["id"]), name=item["name"], unit=item["unit"],
                   storage_area=item["storage_area"] or "Other", existed=item["existed"], barcode=code)


@bp.route("/inventory/barcode", methods=["POST"])
@owner_required
def barcode_link():
    data = request.get_json(silent=True) or {}
    if not data.get("ingredient_id") or not service.clean_barcode(data.get("barcode")):
        return jsonify(error="Pick an item and scan its barcode."), 400
    service.set_barcode(data["ingredient_id"], data["barcode"])
    return jsonify(ok=True)


@bp.route("/inventory/delivery")
@login_required
def delivery():
    loc = default_location_id()
    return render_template("inventory/delivery.html",
                           ingredients=service.list_ingredients(loc),
                           recent=service.recent_deliveries(loc))


@bp.route("/inventory/delivery", methods=["POST"])
@login_required
def delivery_submit():
    ing = request.form.get("ingredient_id")
    qty = request.form.get("qty")
    if ing and qty:
        service.record_delivery(ing, qty, request.form.get("unit_cost"), current_user()["employee_id"])
        flash("Delivery logged.", "info")
    else:
        flash("Pick an ingredient and quantity.", "error")
    return redirect(url_for("inventory.delivery"))
