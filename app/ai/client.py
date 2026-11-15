"""Thin, provider-agnostic wrapper over a chat LLM: gating, a single completion
call, and logging to ai_logs.

Uses whichever key is configured:
  * Anthropic (ANTHROPIC_API_KEY, sk-ant-...)  -> Claude, via the anthropic SDK
  * Google Gemini (GEMINI_API_KEY, AIza...)    -> Gemini, via the REST API

Anthropic wins if both are set. Kept minimal and fully mockable in tests
(patch `_complete`). Adding another provider is a new `_complete_<name>` branch.
"""
from __future__ import annotations

import os
from typing import Optional

from flask import current_app

from .. import db

DEFAULT_ANTHROPIC_MODEL = "claude-opus-5-5"
# "-latest" alias so Google's periodic model retirements don't break us.
DEFAULT_GEMINI_MODEL = "gemini-flash-latest"


def _provider() -> Optional[str]:
    """Which LLM provider is configured, or None. Anthropic takes precedence."""
    cfg = current_app.config
    if (cfg.get("ANTHROPIC_API_KEY") or "").strip():
        return "anthropic"
    if (cfg.get("GEMINI_API_KEY") or "").strip():
        return "gemini"
    return None


def is_configured() -> bool:
    return _provider() is not None


def model_name() -> str:
    if _provider() == "gemini":
        return os.environ.get("GEMINI_MODEL", DEFAULT_GEMINI_MODEL)
    return os.environ.get("ANTHROPIC_MODEL", DEFAULT_ANTHROPIC_MODEL)


def _complete(system: str, user: str, max_tokens: int) -> str:
    """Make the actual API call and return the text. Tests patch this."""
    if _provider() == "gemini":
        return _complete_gemini(system, user, max_tokens)
    return _complete_anthropic(system, user, max_tokens)


def _complete_anthropic(system: str, user: str, max_tokens: int) -> str:
    import anthropic

    client = anthropic.Anthropic(api_key=current_app.config["ANTHROPIC_API_KEY"])
    resp = client.messages.create(
        model=model_name(),
        max_tokens=max_tokens,
        system=system,
        messages=[{"role": "user", "content": user}],
    )
    parts = [b.text for b in resp.content if getattr(b, "type", None) == "text"]
    return "".join(parts).strip()


def _complete_gemini(system: str, user: str, max_tokens: int) -> str:
    import requests

    model = model_name()
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
    body = {
        "systemInstruction": {"parts": [{"text": system}]},
        "contents": [{"role": "user", "parts": [{"text": user}]}],
        "generationConfig": {
            "maxOutputTokens": max_tokens,
            # These are short formatting/extraction tasks, not reasoning tasks.
            # gemini-flash-latest is a "thinking" model that will otherwise spend
            # the whole token budget on thoughts; disabling it keeps flash fast
            # and the output intact. Ignored by non-thinking models.
            "thinkingConfig": {"thinkingBudget": 0},
        },
    }
    resp = requests.post(
        url,
        headers={
            "x-goog-api-key": current_app.config["GEMINI_API_KEY"],
            "Content-Type": "application/json",
        },
        json=body,
        timeout=60,
    )
    resp.raise_for_status()
    cands = resp.json().get("candidates", [])
    if not cands:
        return ""
    parts = cands[0].get("content", {}).get("parts", [])
    return "".join(p.get("text", "") for p in parts).strip()


def complete(system: str, user: str, feature: str, max_tokens: int = 2048,
             employee_id: Optional[str] = None, schedule_id: Optional[str] = None) -> Optional[str]:
    """Return the model's text, or None if AI is unconfigured or the call fails.
    Never raises."""
    if not is_configured():
        return None
    prompt = system + "\n---\n" + user
    try:
        text = _complete(system, user, max_tokens)
        _log(feature, prompt, text, True, None, employee_id, schedule_id)
        return text
    except Exception as e:  # noqa: BLE001 — AI must never break the request
        _log(feature, prompt, None, False, str(e), employee_id, schedule_id)
        return None


def _log(feature, prompt, response, ok, error, employee_id, schedule_id) -> None:
    try:
        db.execute(
            """
            insert into ai_logs (feature, model, employee_id, schedule_id, prompt, response, ok, error)
            values (%s, %s, %s::uuid, %s::uuid, %s, %s, %s, %s)
            """,
            (feature, model_name(), employee_id, schedule_id, prompt, response, ok, error),
        )
    except Exception:  # noqa: BLE001 — logging must never break the request
        pass
