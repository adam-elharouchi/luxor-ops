"""AI layer (Phase 4): optional Claude-API features that sit on top of the
deterministic engine — availability-note parsing and schedule explanation.

Both are gated on ANTHROPIC_API_KEY; the app works fully without it. Every call
is wrapped so a failure never breaks scheduling or availability, and logged to
the ai_logs table. Payloads are privacy-minimal (first names + numbers only —
never emails, phones, or pay). See docs/DECISIONS.md.
"""
