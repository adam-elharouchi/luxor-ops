"""Customer-facing copy rules. Posts, captions and signs never carry the cafe's
sales figures: no order counts, averages, ticket sizes, revenue or trend
percentages. The owner's own offer ("$1 off lattes") is fine.

The model is never handed those figures for copy in the first place; this check
is the second line, for anything it makes up or repeats anyway."""
from __future__ import annotations

import re

RULE = (
    "Never put the cafe's sales figures in anything a customer will read: no order counts, "
    "averages, ticket sizes, revenue, best-seller rankings by number, or percentages about sales "
    "or trends. Describe the item, the time and the offer instead."
)

_PATTERNS = [
    r"\baverag\w*\b", r"\bavg\b", r"\bmedian\b",
    r"\border(s)?\s+(an|a|per)\s+(hour|day|week)\b",
    r"\b\d[\d,.]*\s+(orders|sales|customers|transactions|cups sold|sold)\b",
    r"\bsold\s+\d", r"\bticket\b", r"\brevenue\b", r"\bsales\b",
    r"\d+(\.\d+)?\s*%\s*(below|above|fewer|more|less|down|up|drop|increase|decrease|lift)",
    r"\b(busiest|quietest|slowest)\b",
]
_RE = re.compile("|".join(_PATTERNS), re.IGNORECASE)


def leaks(text: str) -> list:
    """The phrases in `text` that break the rule (empty when it is clean)."""
    return [m.group(0) for m in _RE.finditer(text or "")]
