"""Read a barcode number from a photo, for when the phone's own scanner can't
decode the bars (curved cans, glare, low light). The model reads the digits
printed under the bars; the answer is only used if the barcode's check digit
adds up, so a misread or a guess is thrown away rather than matched."""
from __future__ import annotations

import json
import re
from typing import Optional

from . import client

SYSTEM = (
    "You read product barcodes from photos. Find the barcode in the photo and read the digits "
    "printed under or beside the bars (UPC is 12 digits, EAN is 13 or 8). Read every digit, including "
    "small ones at the far left and right. If you can't read all of them clearly, say so; never guess. "
    'Return ONLY JSON: {"code": "<digits only>"} or {"code": null}. No markdown.'
)


def gtin_ok(code: str) -> bool:
    """True if this UPC/EAN/GTIN's last digit is the correct check digit."""
    if not code.isdigit() or len(code) not in (8, 12, 13, 14):
        return False
    body, check = code[:-1], int(code[-1])
    total = sum(int(d) * (3 if i % 2 == 0 else 1) for i, d in enumerate(reversed(body)))
    return (10 - total % 10) % 10 == check


def parse(text: Optional[str]) -> Optional[str]:
    if not text:
        return None
    try:
        data = json.loads(text[text.index("{"):text.rindex("}") + 1])
    except (ValueError, json.JSONDecodeError):
        return None
    code = re.sub(r"\D", "", str(data.get("code") or ""))
    return code if gtin_ok(code) else None


def read(image: bytes, mime: str, employee_id=None) -> Optional[str]:
    text = client.complete_with_image(SYSTEM, "What is the barcode number in this photo?", image, mime,
                                      feature="barcode_photo", max_tokens=200, employee_id=employee_id)
    return parse(text)
