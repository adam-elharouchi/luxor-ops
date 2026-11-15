"""Unit tests for the Clover/Sling parsers and sales math. No database."""
from __future__ import annotations

from datetime import datetime

from app.sales import calc
from app.sales.clover import parse_clover_orders
from app.sales.sling import parse_sling_csv


def test_clover_parse_rest_shape():
    data = {"orders": {"elements": [{
        "id": "ORD1", "createdTime": 1700000000000, "total": 495,
        "employee": {"id": "EMP9"},
        "lineItems": {"elements": [
            {"item": {"id": "m-latte"}, "name": "Latte", "price": 495, "quantity": 1},
        ]},
    }]}}
    out = parse_clover_orders(data)
    assert len(out) == 1
    o = out[0]
    assert o["clover_order_id"] == "ORD1"
    assert o["total_cents"] == 495
    assert o["employee_clover_id"] == "EMP9"
    assert isinstance(o["ordered_at"], datetime)
    assert o["line_items"][0]["clover_item_id"] == "m-latte"
    assert o["line_items"][0]["price_cents"] == 495


def test_clover_parse_accepts_plain_list_and_skips_bad():
    data = [
        {"id": "A", "createdTime": 1700000000000, "total": 100, "lineItems": {"elements": []}},
        {"id": "B"},  # no createdTime -> skipped
        "garbage",
    ]
    out = parse_clover_orders(data)
    assert [o["clover_order_id"] for o in out] == ["A"]


def test_sling_parse_maps_columns():
    csv_text = "Employee,Email,Clock In,Clock Out,Break\n" \
               "Aisha Haddad,aisha@luxorcafe.test,2026-11-16 08:00,2026-11-16 13:00,30\n"
    res = parse_sling_csv(csv_text)
    assert res["columns"]["clock_in"] == "Clock In"
    row = res["rows"][0]
    assert row["employee_email"] == "aisha@luxorcafe.test"
    assert row["break_minutes"] == 30
    assert row["clock_out"].hour == 13


def test_sling_parse_alternate_headers():
    csv_text = "Name,Start Time,End Time\nBen,11/16/2026 16:00,11/16/2026 19:00\n"
    res = parse_sling_csv(csv_text)
    assert res["columns"]["clock_in"] == "Start Time"
    assert res["rows"][0]["employee_name"] == "Ben"
    assert res["rows"][0]["clock_out"].hour == 19


def test_timesheet_hours_and_labor_cost():
    ci = datetime(2026, 11, 16, 8, 0)
    co = datetime(2026, 11, 16, 13, 0)
    assert calc.timesheet_hours(ci, co, break_minutes=30) == 4.5
    assert calc.labor_cost(4.5, 18.0) == 81.0
    assert calc.timesheet_hours(ci, None) == 0.0


def test_pct():
    assert calc.pct(25, 100) == 25.0
    assert calc.pct(5, 0) is None


def test_staffing_flag():
    # 100 orders at 50 orders/staff -> ideal 2 staff
    assert calc.staffing_flag(1, 100, 50) == "under"
    assert calc.staffing_flag(2, 100, 50) == "ok"
    assert calc.staffing_flag(4, 100, 50) == "over"
