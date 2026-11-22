"""Owner can delete staff, ingredients and menu items. Needs a database;
creates and removes its own rows."""
from __future__ import annotations

import pytest

from app import db
from app.inventory import service as inv
from app.people import service as people

TAG = "temp-del-"


@pytest.fixture(autouse=True)
def require_db(app):
    if not db.ping():
        pytest.skip("No database available")


def _cleanup():
    db.execute("delete from employees where email like 'temp-del-%%@luxorcafe.test'")
    db.execute("delete from menu_items where name like 'Temp Del %%'")
    db.execute("delete from ingredients where name like 'Temp Del %%'")


@pytest.fixture
def team(app):
    with app.app_context():
        _cleanup()
        loc = people.default_location_id()
        ids = {k: people.create_employee(loc, f"Temp Del {k}", f"{TAG}{k}@luxorcafe.test", role, 18, 20, None)
               for k, role in [("owner", "owner"), ("staff", "staff"), ("admin", "staff")]}
        db.execute("update employees set role='admin' where id=%s::uuid", (ids["admin"],))
    yield ids
    with app.app_context():
        _cleanup()


def _sign_in(client, app, emp_id):
    from app.auth import links
    client.get("/login")
    with client.session_transaction() as s:
        csrf = s["_csrf_token"]
    with app.app_context():
        token = links.issue(emp_id)
    client.post("/auth/verify", data={"_csrf": csrf, "t": token})
    return csrf


def _exists(table, row_id):
    return bool(db.query(f"select 1 from {table} where id=%s::uuid", (row_id,)))


def test_owner_deletes_staff(client, app, team):
    csrf = _sign_in(client, app, team["owner"])
    client.post(f"/staff/{team['staff']}/delete", data={"_csrf": csrf})
    with app.app_context():
        assert not _exists("employees", team["staff"])


def test_cannot_delete_admin_or_self(client, app, team):
    csrf = _sign_in(client, app, team["owner"])
    client.post(f"/staff/{team['admin']}/delete", data={"_csrf": csrf})
    client.post(f"/staff/{team['owner']}/delete", data={"_csrf": csrf})
    with app.app_context():
        assert _exists("employees", team["admin"]) and _exists("employees", team["owner"])


def test_staff_cannot_delete(client, app, team):
    csrf = _sign_in(client, app, team["staff"])
    assert client.post(f"/staff/{team['owner']}/delete", data={"_csrf": csrf}).status_code == 403


def test_owner_adds_edits_deletes_menu_item_and_ingredient(client, app, team):
    csrf = _sign_in(client, app, team["owner"])
    client.post("/inventory/ingredients", data={"_csrf": csrf, "name": "Temp Del Syrup", "unit": "oz",
                                                "par_level": "10", "reorder_point": "4"})
    client.post("/inventory/recipes", data={"_csrf": csrf, "name": "Temp Del Latte", "price": "5.25"})
    with app.app_context():
        mi = db.query("select * from menu_items where name='Temp Del Latte'")[0]
        ing = db.query("select * from ingredients where name='Temp Del Syrup'")[0]
        assert mi["price_cents"] == 525
    client.post(f"/inventory/recipes/{mi['id']}/add", data={"_csrf": csrf, "ingredient_id": str(ing["id"]), "quantity": "1"})
    client.post(f"/inventory/recipes/{mi['id']}/details", data={"_csrf": csrf, "name": "Temp Del Latte XL", "price": "6"})
    with app.app_context():
        row = inv.get_menu_item(mi["id"])
        assert row["name"] == "Temp Del Latte XL" and row["price_cents"] == 600 and not row["active"]
    client.post(f"/inventory/ingredients/{ing['id']}/delete", data={"_csrf": csrf})
    client.post(f"/inventory/recipes/{mi['id']}/delete", data={"_csrf": csrf})
    with app.app_context():
        assert not _exists("ingredients", ing["id"]) and not _exists("menu_items", mi["id"])
