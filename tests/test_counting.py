"""Counting on the phone: offline sync, barcodes, shelf photos (AI mocked).
Needs a database; uses its own ingredients and people."""
from __future__ import annotations

import io
import json
from datetime import datetime, timedelta, timezone

import pytest

from app import db
from app.ai import client as ai_client
from app.people import service as people
from conftest import sign_in


@pytest.fixture(autouse=True)
def require_db(app):
    if not db.ping():
        pytest.skip("No database available")


@pytest.fixture
def world(app):
    with app.app_context():
        db.execute("delete from ingredients where name like 'Temp Count %%'")
        db.execute("delete from employees where email like 'temp-count-%%@luxorcafe.test'")
        loc = people.default_location_id()
        ids = {k: people.create_employee(loc, f"Temp Count {k}", f"temp-count-{k}@luxorcafe.test", role, 18, 20, None)
               for k, role in [("staff", "staff"), ("manager", "manager")]}
        for name, unit in [("Temp Count Oat Milk", "each"), ("Temp Count Beans", "g")]:
            db.execute("insert into ingredients (location_id, name, unit, par_level, reorder_point) "
                       "values (%s::uuid, %s, %s, 10, 3)", (loc, name, unit))
        ids["oat"] = db.query("select id from ingredients where name='Temp Count Oat Milk'")[0]["id"]
    yield ids
    with app.app_context():
        db.execute("delete from ingredients where name like 'Temp Count %%'")
        db.execute("delete from employees where email like 'temp-count-%%@luxorcafe.test'")


def _json(client, url, data, csrf):
    return client.post(url, data=json.dumps(data), content_type="application/json", headers={"X-CSRFToken": csrf})


def test_offline_counts_sync_with_their_original_time(client, app, world):
    csrf = sign_in(client, app, world["staff"])
    earlier = (datetime.now(timezone.utc) - timedelta(hours=2)).isoformat()
    r = _json(client, "/inventory/count/sync",
              {"counted_at": earlier, "counts": [{"ingredient_id": str(world["oat"]), "qty": "6"}]}, csrf)
    assert r.get_json() == {"recorded": 1}
    with app.app_context():
        row = db.query("select counted_qty, counted_at from stock_counts where ingredient_id=%s::uuid", (world["oat"],))[0]
    assert float(row["counted_qty"]) == 6
    assert abs((row["counted_at"] - datetime.fromisoformat(earlier)).total_seconds()) < 2


def test_sync_ignores_a_wrong_phone_clock(client, app, world):
    csrf = sign_in(client, app, world["staff"])
    future = (datetime.now(timezone.utc) + timedelta(days=3)).isoformat()
    _json(client, "/inventory/count/sync", {"counted_at": future, "counts": [{"ingredient_id": str(world["oat"]), "qty": 4}]}, csrf)
    with app.app_context():
        row = db.query("select counted_at from stock_counts where ingredient_id=%s::uuid", (world["oat"],))[0]
    assert row["counted_at"] <= datetime.now(timezone.utc)


def test_barcodes_link_for_managers_and_look_up_for_everyone(client, app, world):
    staff = app.test_client()
    csrf_s = sign_in(staff, app, world["staff"])
    assert staff.get("/inventory/barcode/0012345678905").status_code == 404
    assert _json(staff, "/inventory/barcode", {"ingredient_id": str(world["oat"]), "barcode": "0012345678905"}, csrf_s).status_code == 403
    csrf_m = sign_in(client, app, world["manager"])
    assert _json(client, "/inventory/barcode", {"ingredient_id": str(world["oat"]), "barcode": "0012345678905"}, csrf_m).status_code == 200
    found = staff.get("/inventory/barcode/0012345678905").get_json()
    assert found["found"] and found["name"] == "Temp Count Oat Milk"
    assert 'data-barcode="012345678905"' in staff.get("/inventory/count").get_data(as_text=True)


def test_shelf_photo_fills_suggestions(client, app, world, monkeypatch):
    app.config.update(GEMINI_API_KEY="test-key")
    monkeypatch.setattr(ai_client, "_complete_image", lambda s, u, img, mime, m: json.dumps({
        "items": [{"name": "temp count oat milk", "qty": 5, "confidence": "high", "note": "5 cartons"},
                  {"name": "Something Else", "qty": 2}],
        "unrecognised": ["paper cups"]}))
    monkeypatch.setattr(ai_client, "_log", lambda *a, **k: None)
    csrf = sign_in(client, app, world["staff"])
    r = client.post("/inventory/count/photo", headers={"X-CSRFToken": csrf},
                    data={"photo": (io.BytesIO(b"\xff\xd8fakejpeg"), "shelf.jpg", "image/jpeg")},
                    content_type="multipart/form-data")
    d = r.get_json()
    assert r.status_code == 200
    assert [i["name"] for i in d["items"]] == ["Temp Count Oat Milk"] and d["items"][0]["qty"] == 5
    assert d["unrecognised"] == [
        {"name": "Something Else", "qty": 2, "unit": "each", "note": ""},
        {"name": "paper cups", "qty": None, "unit": "each", "note": ""}]
    with app.app_context():
        assert not db.query("select 1 from stock_counts where ingredient_id=%s::uuid", (world["oat"],))  # nothing saved


def test_shelf_photo_counts_things_not_on_the_list(client, app, world, monkeypatch):
    app.config.update(GEMINI_API_KEY="test-key")
    monkeypatch.setattr(ai_client, "_complete_image", lambda s, u, img, mime, m: json.dumps({
        "items": [],
        "unrecognised": [{"name": "Sprite 12 oz can", "qty": 9, "unit": "each", "note": "one row of 9"},
                         {"name": "Temp Count Beans", "qty": 3},      # on the list after all: not offered
                         {"name": "Mystery jar", "qty": -1, "unit": "litres"}]}))
    monkeypatch.setattr(ai_client, "_log", lambda *a, **k: None)
    csrf = sign_in(client, app, world["staff"])
    d = client.post("/inventory/count/photo", headers={"X-CSRFToken": csrf},
                    data={"photo": (io.BytesIO(b"\xff\xd8fakejpeg"), "shelf.jpg", "image/jpeg")},
                    content_type="multipart/form-data").get_json()
    assert d["unrecognised"] == [
        {"name": "Sprite 12 oz can", "qty": 9, "unit": "each", "note": "one row of 9"},
        {"name": "Mystery jar", "qty": None, "unit": "each", "note": ""}]


def test_staff_add_an_item_from_a_photo_without_a_barcode(client, app, world):
    csrf = sign_in(client, app, world["staff"])
    r = _json(client, "/inventory/barcode/new", {"name": "Temp Count Sprite Can", "unit": "each", "storage_area": "Fridge"}, csrf)
    d = r.get_json()
    assert r.status_code == 200 and not d["existed"] and d["barcode"] is None and d["storage_area"] == "Fridge"
    again = _json(client, "/inventory/barcode/new", {"name": "temp count sprite can"}, csrf).get_json()
    assert again["existed"] and again["id"] == d["id"]
    with app.app_context():
        row = db.query("select barcode, par_level from ingredients where id=%s::uuid", (d["id"],))[0]
    assert row["barcode"] is None and float(row["par_level"]) == 0
    assert _json(client, "/inventory/barcode/new", {"name": "x", "barcode": "!!"}, csrf).status_code == 400


def test_photo_rejects_non_images(client, app, world):
    app.config.update(GEMINI_API_KEY="test-key")
    csrf = sign_in(client, app, world["staff"])
    r = client.post("/inventory/count/photo", headers={"X-CSRFToken": csrf},
                    data={"photo": (io.BytesIO(b"hello"), "notes.txt", "text/plain")}, content_type="multipart/form-data")
    assert r.status_code == 400


COKE_UPC = "049000028911"       # a 12 oz Coca-Cola can


def test_upc_and_ean_spellings_of_one_can_match(client, app, world):
    csrf = sign_in(client, app, world["manager"])
    assert _json(client, "/inventory/barcode", {"ingredient_id": str(world["oat"]), "barcode": "0" + COKE_UPC}, csrf).status_code == 200
    for spelling in (COKE_UPC, "0" + COKE_UPC, "00" + COKE_UPC):      # UPC-A, EAN-13, GTIN-14
        assert client.get(f"/inventory/barcode/{spelling}").get_json()["name"] == "Temp Count Oat Milk"


def test_check_digit():
    from app.ai import barcode
    assert barcode.gtin_ok(COKE_UPC) and barcode.gtin_ok("0" + COKE_UPC) and barcode.gtin_ok("96385074")
    assert not barcode.gtin_ok("049000028912") and not barcode.gtin_ok("12345")


def _barcode_photo(client, app, world, monkeypatch, reply):
    app.config.update(GEMINI_API_KEY="test-key")
    monkeypatch.setattr(ai_client, "_complete_image", lambda s, u, img, mime, m: reply)
    monkeypatch.setattr(ai_client, "_log", lambda *a, **k: None)
    csrf = sign_in(client, app, world["staff"])
    return client.post("/inventory/barcode/photo", headers={"X-CSRFToken": csrf},
                       data={"photo": (io.BytesIO(b"\xff\xd8fakejpeg"), "can.jpg", "image/jpeg")},
                       content_type="multipart/form-data")


def test_barcode_photo_reads_the_digits(client, app, world, monkeypatch):
    r = _barcode_photo(client, app, world, monkeypatch, '{"code": "0 49000 02891 1"}')
    assert r.status_code == 200 and r.get_json() == {"code": COKE_UPC}


def test_barcode_photo_throws_away_a_misread(client, app, world, monkeypatch):
    r = _barcode_photo(client, app, world, monkeypatch, '{"code": "049000028912"}')   # wrong check digit
    assert r.status_code == 422 and "type the number" in r.get_json()["error"]
    r = _barcode_photo(client, app, world, monkeypatch, '{"code": null}')
    assert r.status_code == 422


def test_anyone_counting_can_add_a_scanned_item(client, app, world):
    csrf = sign_in(client, app, world["staff"])
    page = client.get("/inventory/count").get_data(as_text=True)
    assert 'id="scan-new"' in page and 'id="scan-link-select"' not in page     # staff add; only managers relink
    r = _json(client, "/inventory/barcode/new", {"name": "Temp Count Coke Can", "unit": "each",
                                                 "storage_area": "Fridge", "barcode": "0" + COKE_UPC}, csrf)
    d = r.get_json()
    assert r.status_code == 200 and d["name"] == "Temp Count Coke Can" and not d["existed"]
    assert d["barcode"] == COKE_UPC and d["storage_area"] == "Fridge"
    assert client.get(f"/inventory/barcode/{COKE_UPC}").get_json()["name"] == "Temp Count Coke Can"
    # scanning it again and "adding" returns the same item instead of a duplicate
    again = _json(client, "/inventory/barcode/new", {"name": "Something", "barcode": COKE_UPC}, csrf).get_json()
    assert again["id"] == d["id"] and again["existed"]


def test_adding_a_name_already_on_the_list_links_it(client, app, world):
    csrf = sign_in(client, app, world["staff"])
    d = _json(client, "/inventory/barcode/new", {"name": "temp count oat milk", "barcode": "96385074"}, csrf).get_json()
    assert d["id"] == str(world["oat"]) and d["existed"]
    with app.app_context():
        assert db.query("select barcode from ingredients where id=%s::uuid", (world["oat"],))[0]["barcode"] == "96385074"
    assert _json(client, "/inventory/barcode/new", {"name": "", "barcode": "96385074"}, csrf).status_code == 400


DIET_COKE_UPCE, DIET_COKE_UPCA = "04965802", "049000006582"     # the short code on a Diet Coke 12 oz can


def test_short_upce_codes_are_written_out_in_full():
    from app.inventory.service import clean_barcode, expand_upce
    assert expand_upce(DIET_COKE_UPCE) == DIET_COKE_UPCA
    assert clean_barcode(DIET_COKE_UPCE) == DIET_COKE_UPCA == clean_barcode("0" + DIET_COKE_UPCA)
    assert expand_upce("04965803") is None                  # bad check digit: left alone
    assert clean_barcode("96385074") == "96385074"          # an EAN-8 stays as it is


def test_barcode_photo_accepts_a_upce_reading(client, app, world, monkeypatch):
    # The real failure: the AI read 04965802 correctly and the old check threw it away.
    r = _barcode_photo(client, app, world, monkeypatch, '{"code": "04965802"}')
    assert r.status_code == 200 and r.get_json() == {"code": DIET_COKE_UPCA}
