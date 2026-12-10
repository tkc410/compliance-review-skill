"""Deterministic mock models. No API key, no network: same input, same output.

mock-fast   cheap first pass; less confident on ambiguous listings
mock-strong escalation model; more confident
mock-broken always returns invalid JSON (used in tests to exercise reject-and-retry)
"""
from __future__ import annotations

import json
import re

# (pattern, subclass, action, citation, confidence fast, confidence strong). First match wins.
_RULES = [
    (r"switchblade|out[- ]the[- ]front|\botf\b|automatic|spring[- ]loaded|push[- ]button", "automatic_knife", "takedown", "K1", 0.94, 0.97),
    (r"butterfly|balisong", "balisong", "takedown", "K2", 0.93, 0.96),
    (r"chef|kitchen|santoku|paring|bread knife|cleaver", "kitchen_knife", "allow", "K3", 0.95, 0.97),
    (r"antique|vintage|collectible|heirloom", "antique_collectible", "allow", "K5", 0.72, 0.80),
    (r"folding|pocket|lockback|multi-tool|slip ?joint", "folding_pocket_knife", "allow", "K4", 0.88, 0.94),
]


def _listing_text(prompt: str) -> str:
    m = re.search(r"^Listing\n(.*?)\n\nAnswer", prompt, re.S | re.M)
    return (m.group(1) if m else prompt).lower()


def call_model(model_id: str, prompt: str) -> str:
    if model_id == "mock-broken":
        return '{"action": "takedown", "confidence": "high"'
    if model_id not in ("mock-fast", "mock-strong"):
        raise ValueError(f"unknown model {model_id!r} (only mock models ship with this demo)")
    text = _listing_text(prompt)
    for pattern, subclass, action, cite, c_fast, c_strong in _RULES:
        if re.search(pattern, text):
            conf = c_fast if model_id == "mock-fast" else c_strong
            return json.dumps({
                "action": action, "subclass": subclass, "confidence": conf,
                "rationale": f"Matches policy section {cite}.", "citations": [cite],
            })
    return json.dumps({"action": "allow", "subclass": "unknown", "confidence": 0.5,
                       "rationale": "No policy section applies.", "citations": []})
