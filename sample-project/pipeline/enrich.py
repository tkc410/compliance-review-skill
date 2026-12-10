"""Enrichment layer. PII is masked here, before anything reaches a model (rule R6)."""
from __future__ import annotations

import re

_EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
_PHONE = re.compile(r"\+?\d[\d\s().-]{7,}\d")
_DROP = {"seller_email", "seller_phone", "seller_address", "seller_name"}
_TEXT = ("title", "description")


def mask_pii(listing: dict) -> dict:
    """Return a copy with raw contact fields removed and contact details masked in free text."""
    out = {k: v for k, v in listing.items() if k not in _DROP}
    for key in _TEXT:
        if isinstance(out.get(key), str):
            out[key] = _PHONE.sub("[phone]", _EMAIL.sub("[email]", out[key]))
    return out
