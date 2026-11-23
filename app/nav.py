"""The menu, in one place.

Desktop shows a few top-level items, each opening a short list of related
pages; the phone shows the same groups as sections plus a bottom tab bar for
the four places people go most. Pages that don't exist yet, or that the
signed-in person can't open, are left out automatically.
"""
from __future__ import annotations

from flask import current_app, request, url_for

MANAGER_ROLES = ("owner", "admin", "manager")   # run the cafe
PAY_ROLES = ("owner", "admin")                  # also see pay

# (label, [(endpoint, label, roles or None)])  None = everyone in this menu
_TEAM_GROUPS = [
    ("Schedule", [
        ("scheduling.schedule", "Build the schedule", None),
        ("scheduling.offers_review", "Shift offers", None),
        ("availability.dashboard", "Availability & time off", None),
        ("settings.coverage", "Coverage needs", None),
        ("scheduling.my_shifts", "My shifts", ("manager",)),
        ("availability.my_availability", "My availability", ("manager",)),
    ]),
    ("Team", [
        ("people.staff_list", "Staff", None),
        ("people.pay", "Pay", PAY_ROLES),
        ("people.positions_list", "Positions", None),
    ]),
    ("Inventory", [
        ("inventory.ingredients", "Stock", None),
        ("inventory.count", "Count", None),
        ("inventory.delivery", "Delivery", None),
        ("inventory.reorder", "Reorder", None),
        ("inventory.recipes", "Menu & recipes", None),
        ("inventory.variance", "Variance", None),
    ]),
]
_TEAM_TABS = [("main.index", "Home", "home"), ("scheduling.schedule", "Schedule", "calendar"),
              ("inventory.ingredients", "Inventory", "box"), ("people.staff_list", "Team", "people")]

_STAFF_ITEMS = [
    ("main.index", "Home"),
    ("scheduling.my_shifts", "My shifts"),
    ("availability.my_availability", "Availability"),
    ("availability.my_time_off", "Time off"),
    ("inventory.count", "Count"),
]
_STAFF_TABS = [("main.index", "Home", "home"), ("scheduling.my_shifts", "Shifts", "calendar"),
               ("availability.my_availability", "Availability", "clock"), ("inventory.count", "Count", "box")]


def _exists(endpoint: str) -> bool:
    return endpoint in current_app.view_functions


def _item(endpoint, label, icon=None):
    return {"endpoint": endpoint, "label": label, "icon": icon, "url": url_for(endpoint),
            "active": request.endpoint == endpoint}


def build(user, impersonator) -> dict:
    """{"links": [...], "groups": [...], "tabs": [...], "account": [...]}."""
    if not user:
        return {"links": [], "groups": [], "tabs": [], "account": []}
    role = user.get("role")
    account = []
    if role in MANAGER_ROLES:
        links = [_item("main.index", "Home")]
        groups = []
        for label, entries in _TEAM_GROUPS:
            items = [_item(e, l) for e, l, roles in entries
                     if _exists(e) and (roles is None or role in roles)]
            if items:
                groups.append({"label": label, "children": items,
                               "active": any(i["active"] for i in items)})
        if _exists("promotions.index"):
            groups.append({"label": "Promotions", "children": None, "active": request.blueprint == "promotions",
                           "url": url_for("promotions.index")})
        tabs = [_item(e, l, i) for e, l, i in _TEAM_TABS if _exists(e)]
        account += [_item("settings.settings_home", "Settings"), _item("sales.import_page", "Import sales")]
        if role == "admin" and not impersonator:
            account.append(_item("auth.view_as_page", "View as someone"))
    else:
        links = [_item(e, l) for e, l in _STAFF_ITEMS if _exists(e)]
        groups = []
        tabs = [_item(e, l, i) for e, l, i in _STAFF_TABS if _exists(e)]
        if _exists("scheduling.offers_mine"):
            account.append(_item("scheduling.offers_mine", "Shift offers"))
    # Light up the tab for the section you're in, not only the exact page.
    section = {"scheduling": "calendar", "availability": "clock" if role not in MANAGER_ROLES else "calendar",
               "settings": "calendar", "inventory": "box", "people": "people", "main": "home"}.get(request.blueprint)
    for t in tabs:
        t["active"] = t["active"] or (section is not None and t["icon"] == section)
    return {"links": links, "groups": groups, "tabs": tabs, "account": account}
