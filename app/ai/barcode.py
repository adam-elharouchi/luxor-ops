"""Read a barcode number from a photo, for when the phone's own scanner can't
decode the bars (curved cans, glare, low light). The model reads the digits
printed under the bars; the answer is only used if the barcode's check digit
(after writing a short UPC-E out in full) adds up, so a misread or a guess is thrown away rather than matched."""
from __future__ import annotations

import json
import re
from typing import Optional

from . import client
from ..inventory.service import clean_barcode, gtin_ok  # noqa: F401  (gtin_ok re-exported for tests)

SYSTEM = (
    "You read product barcodes from photos. Find the barcode in the photo and read the digits "
    "printed under or beside the bars (UPC-A is 12 digits; small cans and bottles often have a short 8-digit UPC-E; EAN is 13 or 8). Read every digit, including "
    "small ones at the far left and right. If you can't read all of them clearly, say so; never guess. "
    'Return ONLY JSON: {"code": "<digits only>"} or {"code": null}. No markdown.'
)


def parse(text: Optional[str]) -> Optional[str]:
    if not text:
        return None
    try:
        data = json.loads(text[text.index("{"):text.rindex("}") + 1])
    except (ValueError, json.JSONDecodeError):
        return None
    code = clean_barcode(re.sub(r"\D", "", str(data.get("code") or ""))) or ""
    return code if gtin_ok(code) else None


def read(image: bytes, mime: str, employee_id=None) -> Optional[str]:
    text = client.complete_with_image(SYSTEM, "What is the barcode number in this photo?", image, mime,
                                      feature="barcode_photo", max_tokens=200, employee_id=employee_id)
    return parse(text)
