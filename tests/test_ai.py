"""Tests for the AI layer. The Anthropic SDK is mocked (patch client._complete),
so no key or network is needed. Covers the no-key fallback, explanation, note
parsing, and privacy-minimal payloads."""
from __future__ import annotations

import json
from datetime import date

import pytest

from app import create_app, db
from app.ai import client as ai_client
from app.ai import explain as ai_explain
from app.ai import parse as ai_parse


def _app(**cfg):
    app = create_app()
    app.config.update(cfg)
    return app


def test_no_key_everything_returns_none():
    app = _app(ANTHROPIC_API_KEY="", GEMINI_API_KEY="")
    with app.app_context():
        assert ai_client.is_configured() is False
        assert ai_client.complete("s", "u", "explain_schedule") is None
        assert ai_explain.explain_schedule([], [], "wk") is None
        assert ai_parse.parse_note("No Tuesdays after 3pm", today=date(2026, 11, 1)) is None


def test_gemini_provider_parses_rest_response(monkeypatch):
    """With only a Gemini key set, provider detection picks Gemini and the REST
    response shape is parsed. The HTTP call itself is mocked (no key/network)."""
    app = _app(ANTHROPIC_API_KEY="", GEMINI_API_KEY="test-key")
    _fake_gemini(monkeypatch, [(200, "Coverage is met.")])
    with app.app_context():
        assert ai_client.is_configured() is True
        assert ai_client.model_name() == "gemini-flash-lite-latest"
        assert ai_client._complete("s", "u", 100) == "Coverage is met."


def _fake_gemini(monkeypatch, replies):
    """Replace requests.post with canned (status, text) replies, in order.
    Returns the list of calls made, as (model, sent_thinking_config)."""
    import requests

    calls = []
    queue = list(replies)
    ai_client._REJECTS_THINKING_CONFIG.clear()

    class FakeResp:
        def __init__(self, status, text):
            self.status_code, self._text = status, text

        def raise_for_status(self):
            if self.status_code >= 400:
                raise requests.HTTPError(f"{self.status_code} error")

        def json(self):
            return {"candidates": [{"content": {"parts": [{"text": self._text}]}}]}

    def post(url, **kwargs):
        model = url.split("/models/")[1].split(":")[0]
        calls.append((model, "thinkingConfig" in kwargs["json"]["generationConfig"]))
        return FakeResp(*queue.pop(0))

    monkeypatch.setattr(requests, "post", post)
    return calls


def test_gemini_retries_without_thinking_config_on_400(monkeypatch):
    """Some models reject thinkingBudget=0 with a 400; the same model is then
    asked again without that setting."""
    app = _app(ANTHROPIC_API_KEY="", GEMINI_API_KEY="test-key")
    calls = _fake_gemini(monkeypatch, [(400, ""), (200, "ok")])
    with app.app_context():
        assert ai_client._complete("s", "u", 100) == "ok"
    assert calls == [("gemini-flash-lite-latest", True), ("gemini-flash-lite-latest", False)]


def test_gemini_falls_back_to_second_model_when_overloaded(monkeypatch):
    app = _app(ANTHROPIC_API_KEY="", GEMINI_API_KEY="test-key")
    calls = _fake_gemini(monkeypatch, [(503, ""), (200, "from fallback")])
    with app.app_context():
        assert ai_client._complete("s", "u", 100) == "from fallback"
    assert [m for m, _ in calls] == ["gemini-flash-lite-latest", "gemini-flash-latest"]


def test_gemini_failure_on_both_models_raises_for_complete_to_catch(monkeypatch):
    import requests

    app = _app(ANTHROPIC_API_KEY="", GEMINI_API_KEY="test-key")
    calls = _fake_gemini(monkeypatch, [(503, ""), (503, "")])
    with app.app_context():
        with pytest.raises(requests.HTTPError):
            ai_client._complete("s", "u", 100)
    assert len(calls) == 2


def test_explain_with_mock(monkeypatch):
    app = _app(ANTHROPIC_API_KEY="test-key")
    monkeypatch.setattr(ai_client, "_complete", lambda s, u, m: "Coverage is met. Gabe is over his target.")
    with app.app_context():
        rows = [{"name": "Gabe Thompson", "hours": 35, "target_hours": 16.5,
                 "opens": 0, "closes": 5, "weekends": 0}]
        txt = ai_explain.explain_schedule(rows, [], "Nov 16")
        assert txt and "Gabe" in txt


def test_explain_payload_is_privacy_minimal():
    rows = [{"name": "Gabe Thompson", "hours": 35, "target_hours": 16.5,
             "opens": 0, "closes": 5, "weekends": 0}]
    payload = ai_explain.build_payload(rows, [], "Nov 16")
    assert payload["staff"][0]["name"] == "Gabe"        # first name only
    assert "Thompson" not in json.dumps(payload)        # no surname leaked


def test_parse_with_mock(monkeypatch):
    app = _app(ANTHROPIC_API_KEY="test-key")
    canned = '[{"start":"2026-12-08T15:00","end":"2026-12-08T23:59","reason":"finals"}]'
    monkeypatch.setattr(ai_client, "_complete", lambda s, u, m: "Sure, here you go: " + canned)
    with app.app_context():
        items = ai_parse.parse_note("No Tuesdays after 3pm during finals Dec 8-19",
                                    today=date(2026, 11, 1))
        assert items is not None and len(items) == 1
        assert items[0]["reason"] == "finals"
        assert items[0]["end"] > items[0]["start"]


def test_parse_handles_non_json(monkeypatch):
    app = _app(ANTHROPIC_API_KEY="test-key")
    monkeypatch.setattr(ai_client, "_complete", lambda s, u, m: "sorry, no structured data")
    with app.app_context():
        assert ai_parse.parse_note("whatever", today=date(2026, 11, 1)) is None


def test_parse_empty_note_returns_empty_list():
    app = _app(ANTHROPIC_API_KEY="test-key")
    with app.app_context():
        assert ai_parse.parse_note("   ") == []


def test_ai_call_is_logged(monkeypatch):
    app = _app(ANTHROPIC_API_KEY="test-key")
    with app.app_context():
        if not db.ping():
            pytest.skip("no database")
        before = db.query("select count(*) as n from ai_logs")[0]["n"]
        monkeypatch.setattr(ai_client, "_complete", lambda s, u, m: "ok")
        ai_client.complete("s", "u", "explain_schedule")
        after = db.query("select count(*) as n from ai_logs")[0]["n"]
        assert after == before + 1


def test_gemini_remembers_a_model_that_rejects_thinking_config(monkeypatch):
    app = _app(ANTHROPIC_API_KEY="", GEMINI_API_KEY="test-key")
    calls = _fake_gemini(monkeypatch, [(400, ""), (200, "one"), (200, "two")])
    with app.app_context():
        assert ai_client._complete("s", "u", 100) == "one"
        assert ai_client._complete("s", "u", 100) == "two"
    assert calls == [("gemini-flash-lite-latest", True), ("gemini-flash-lite-latest", False),
                     ("gemini-flash-lite-latest", False)]


def test_api_keys_are_stripped_of_stray_whitespace(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", " AQ.example-key-123\n")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "  ")
    from app.config import build_config
    cfg = build_config()
    assert cfg["GEMINI_API_KEY"] == "AQ.example-key-123"
    assert cfg["ANTHROPIC_API_KEY"] == ""


def test_logged_errors_never_contain_the_key():
    app = _app(ANTHROPIC_API_KEY="", GEMINI_API_KEY="AQ.secret-key-abcdef")
    with app.app_context():
        msg = "Invalid header value: ' AQ.secret-key-abcdef'"
        assert "secret" not in ai_client._redact(msg)
        assert ai_client._redact(None) is None
