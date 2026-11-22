from __future__ import annotations

from flask import abort, flash, redirect, render_template, request, url_for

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
    return render_template("inventory/count.html",
                           groups=service.ingredients_by_area(default_location_id()))


@bp.route("/inventory/count", methods=["POST"])
@login_required
def count_submit():
    n = service.record_counts(request.form, current_user()["employee_id"])
    flash(f"Recorded {n} count(s)." if n else "No counts entered.", "info")
    return redirect(url_for("inventory.count"))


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
