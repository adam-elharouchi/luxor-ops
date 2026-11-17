"""Tests for the promotion suggester's pure logic and the AI wording step.
No database or network: sales and stock are passed in, and the AI call is mocked."""
from __future__ import annotations

from app import create_app
from app.ai import client as ai_client
from app.ai import promo as ai_promo
from app.promotions import calc


def _week(weekday_hours, weekend_hours):
    cells = {}
    for d in range(5):
        cells.update({(d, h): n for h, n in weekday_hours.items()})
    for d in (5, 6):
        cells.update({(d, h): n for h, n in weekend_hours.items()})
    return cells


BUSY_MORNING = {8: 20, 9: 18, 10: 12, 11: 12, 12: 16, 13: 14, 14: 5, 15: 4, 16: 6, 17: 12}
ITEMS = [
    {"name": "Latte", "qty": 1000, "qty_recent": 250, "ingredients": ["Milk", "Espresso"]},
    {"name": "Turkey Sandwich", "qty": 160, "qty_recent": 28, "ingredients": ["Bread", "Turkey"]},
    {"name": "Hazelnut Latte", "qty": 180, "qty_recent": 30, "ingredients": ["Milk", "Hazelnut Syrup"]},
    {"name": "Macaron", "qty": 10, "qty_recent": 0, "ingredients": ["Milk"]},
]
STOCK = {"Milk": "ok", "Espresso": "ok", "Bread": "ok", "Turkey": "ok", "Hazelnut Syrup": "reorder"}


def test_quietest_block_is_the_afternoon_lull():
    block = calc.quietest_block(_week(BUSY_MORNING, BUSY_MORNING), calc.WEEKDAYS)
    assert (block["start"], block["end"]) == (14, 17)
    assert round(block["avg_per_hour"], 1) == 5.0
    assert block["peak_per_hour"] == 20


def test_quietest_block_ignores_hours_the_cafe_is_closed():
    cells = _week({**BUSY_MORNING, 18: 0, 19: 0, 20: 0}, BUSY_MORNING)
    assert calc.quietest_block(cells, calc.WEEKDAYS)["start"] == 14


def test_quietest_day():
    weekend = {h: n * 0.5 for h, n in BUSY_MORNING.items()}
    cells = _week(BUSY_MORNING, weekend)
    cells[(6, 8)] -= 1                       # Sunday slightly below Saturday
    day = calc.quietest_day(cells)
    assert day["day"] == 6 and day["orders"] < day["other_days_avg"]


def test_slipping_items_ranks_by_pace_and_skips_tiny_items():
    names = [i["name"] for i in calc.slipping_items(ITEMS, recent_days=14, total_days=56)]
    assert names == ["Hazelnut Latte", "Turkey Sandwich"]      # Macaron too small, Latte on pace


def test_suggest_never_promotes_an_item_short_on_stock():
    out = calc.suggest(_week(BUSY_MORNING, BUSY_MORNING), ITEMS, STOCK, avg_ticket=8.0,
                       recent_days=14, total_days=56)
    by_id = {s["id"]: s for s in out["suggestions"]}
    assert by_id["quiet-hours"]["when"] == "Monday to Friday, 2pm–5pm"
    assert by_id["quiet-hours"]["item"] == "Latte"
    assert by_id["slipping-item"]["item"] == "Turkey Sandwich"   # not Hazelnut Latte
    assert all(s["item"] != "Hazelnut Latte" for s in out["suggestions"])
    assert len(out["held_back"]) == 1 and "Hazelnut Syrup" in out["held_back"][0]


def test_suggest_with_nothing_in_stock_suggests_nothing():
    empty = {name: "reorder" for name in STOCK}
    out = calc.suggest(_week(BUSY_MORNING, BUSY_MORNING), ITEMS, empty, 8.0, 14, 56)
    assert out["suggestions"] == []


def test_even_sales_produce_no_quiet_hours_suggestion():
    flat = {h: 10 for h in range(8, 18)}
    out = calc.suggest(_week(flat, flat), ITEMS[:1], STOCK, 8.0, 14, 56)
    assert out["suggestions"] == []


SUGGESTION = {"id": "quiet-hours", "title": "Weekday 2pm–5pm special on Latte",
              "when": "Monday to Friday, 2pm–5pm", "item": "Latte"}


def _ai_app():
    app = create_app()
    app.config.update(ANTHROPIC_API_KEY="test-key")
    return app


def test_draft_post_reads_json_even_with_extra_prose(monkeypatch):
    sent = {}

    def fake(system, user, max_tokens):
        sent["user"] = user
        return 'Here you go: {"caption": "Afternoon lattes, $1 off. #LuxorCafe", "sign": "$1 off lattes 2-5pm"}'

    monkeypatch.setattr(ai_client, "_complete", fake)
    monkeypatch.setattr(ai_client, "_log", lambda *a, **k: None)
    with _ai_app().app_context():
        post = ai_promo.draft_post(SUGGESTION, "$1 off any Latte")
    assert post == {"caption": "Afternoon lattes, $1 off. #LuxorCafe", "sign": "$1 off lattes 2-5pm"}
    assert "$1 off any Latte" in sent["user"]


def test_draft_post_returns_none_for_unreadable_reply(monkeypatch):
    monkeypatch.setattr(ai_client, "_complete", lambda s, u, m: "sorry, I can't")
    monkeypatch.setattr(ai_client, "_log", lambda *a, **k: None)
    with _ai_app().app_context():
        assert ai_promo.draft_post(SUGGESTION) is None


def test_payload_has_no_offer_when_none_given():
    assert ai_promo.build_payload(SUGGESTION, "   ")["offer"] is None
