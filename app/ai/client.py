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
# "-latest" aliases so Google's periodic model retirements don't break us. The
# lite model is the default because it answers in seconds; the full flash model
# has been slow and overloaded on the free tier, so it is only the fallback.
DEFAULT_GEMINI_MODEL = "gemini-flash-lite-latest"
GEMINI_FALLBACK_MODEL = "gemini-flash-latest"
# Per request. Two models can be tried, so the AI step is bounded at twice this.
GEMINI_TIMEOUT_SECONDS = 30
# Models that answered 400 to thinkingConfig in this process (the lite model does).
_REJECTS_THINKING_CONFIG: set = set()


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


def _gemini_models() -> list:
    """The configured model, then one other to try if it is unavailable."""
    primary = model_name()
    other = GEMINI_FALLBACK_MODEL if primary != GEMINI_FALLBACK_MODEL else DEFAULT_GEMINI_MODEL
    return [primary, other]


def _gemini_post(model: str, system: str, user: str, max_tokens: int, thinking_off: bool,
                 image: Optional[tuple] = None):
    import base64

    import requests

    config: dict = {"maxOutputTokens": max_tokens}
    if thinking_off:
        config["thinkingConfig"] = {"thinkingBudget": 0}
    return requests.post(
        f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
        headers={
            "x-goog-api-key": current_app.config["GEMINI_API_KEY"],
            "Content-Type": "application/json",
        },
        json={
            "systemInstruction": {"parts": [{"text": system}]},
            "contents": [{"role": "user", "parts": (
                [{"inline_data": {"mime_type": image[1], "data": base64.b64encode(image[0]).decode()}}]
                if image else []) + [{"text": user}]}],
            "generationConfig": config,
        },
        timeout=GEMINI_TIMEOUT_SECONDS,
    )


def _complete_gemini(system: str, user: str, max_tokens: int, image: Optional[tuple] = None) -> str:
    """Ask the configured model; if it is overloaded, rate-limited or unreachable
    (the free tier is at busy times), ask one fallback model before giving up."""
    import requests

    error: Optional[Exception] = None
    for model in _gemini_models():
        try:
            # These are short formatting/extraction tasks, so ask for no
            # "thinking": a thinking model can otherwise spend the whole token
            # budget on thoughts. Models that reject the setting answer 400, and
            # get the same request without it.
            resp = _gemini_post(model, system, user, max_tokens,
                                thinking_off=model not in _REJECTS_THINKING_CONFIG, image=image)
            if resp.status_code == 400 and model not in _REJECTS_THINKING_CONFIG:
                _REJECTS_THINKING_CONFIG.add(model)   # don't pay for the failed attempt again
                resp = _gemini_post(model, system, user, max_tokens, thinking_off=False, image=image)
            resp.raise_for_status()
        except requests.RequestException as e:
            error = e
            continue
        cands = resp.json().get("candidates", [])
        if not cands:
            return ""
        parts = cands[0].get("content", {}).get("parts", [])
        return "".join(p.get("text", "") for p in parts).strip()
    raise error  # type: ignore[misc]  # the loop always runs, so this is set


def _complete_image(system: str, user: str, image: bytes, mime: str, max_tokens: int) -> str:
    """One call with a photo attached. Tests patch this."""
    if _provider() == "gemini":
        return _complete_gemini(system, user, max_tokens, image=(image, mime))
    import base64

    import anthropic

    client = anthropic.Anthropic(api_key=current_app.config["ANTHROPIC_API_KEY"])
    resp = client.messages.create(
        model=model_name(), max_tokens=max_tokens, system=system,
        messages=[{"role": "user", "content": [
            {"type": "image", "source": {"type": "base64", "media_type": mime,
                                         "data": base64.b64encode(image).decode()}},
            {"type": "text", "text": user}]}],
    )
    return "".join(b.text for b in resp.content if getattr(b, "type", None) == "text").strip()


def complete_with_image(system: str, user: str, image: bytes, mime: str, feature: str,
                        max_tokens: int = 2048, employee_id: Optional[str] = None) -> Optional[str]:
    """Like complete(), with a photo. The photo itself is not stored in the log."""
    if not is_configured():
        return None
    prompt = system + "\n---\n" + user + f"\n[photo: {mime}, {len(image) // 1024} KB]"
    try:
        text = _complete_image(system, user, image, mime, max_tokens)
        _log(feature, prompt, text, True, None, employee_id, None)
        return text
    except Exception as e:  # noqa: BLE001
        _log(feature, prompt, None, False, str(e), employee_id, None)
        return None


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


def _redact(text):
    """Remove configured API keys from text before it is stored. Some HTTP
    errors quote the offending header, key included."""
    if not text:
        return text
    for name in ("ANTHROPIC_API_KEY", "GEMINI_API_KEY"):
        key = (current_app.config.get(name) or "").strip()
        if len(key) >= 8:
            text = text.replace(key, "[redacted]")
    return text


def _log(feature, prompt, response, ok, error, employee_id, schedule_id) -> None:
    error = _redact(error)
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
