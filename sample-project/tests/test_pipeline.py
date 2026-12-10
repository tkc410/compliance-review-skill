import json

import pytest

from pipeline import decide as d
from pipeline.enrich import mask_pii
from pipeline.schema import SchemaError, parse_and_validate
from pipeline.trace import trace_path

KNIFE = {"title": "Classic switchblade, 4 inch blade", "description": "Good condition.", "category": "Knives", "seller_region": "TX"}


def test_clear_violation_goes_to_auto_lane():
    out = d.decide(KNIFE)
    assert out["lane"] == "auto" and out["action"] == "takedown"
    assert out["model_id"] == "mock-fast"  # confident enough, no escalation


def test_unsure_cheap_model_escalates_to_strong_model():
    out = d.decide({**KNIFE, "title": "Lockback folding knife"})
    assert out["model_id"] == "mock-strong" and out["lane"] == "auto"


def test_collectible_routes_to_human():
    out = d.decide({**KNIFE, "title": "Antique bowie knife, display only"})
    assert out["lane"] == "human" and out["action"] == "queue_human"


def test_invalid_output_is_rejected_not_repaired():
    with pytest.raises(SchemaError):
        parse_and_validate('{"action": "takedown", "subclass": "x", "confidence": "high", "rationale": "", "citations": []}')
    out = d.decide(KNIFE, models=["mock-broken"])
    assert out["verdict"] is None and out["schema_result"] == "rejected" and out["lane"] == "human"


def test_pii_masked_before_prompt():
    listing = {**KNIFE, "description": "Call 555-123-4567 or mail a.b@example.com", "seller_email": "a.b@example.com"}
    masked = mask_pii(listing)
    assert "seller_email" not in masked
    assert "[phone]" in masked["description"] and "[email]" in masked["description"]


def test_every_decision_writes_full_trace():
    d.decide(KNIFE, principal="svc:test")
    rec = json.loads(trace_path().read_text().splitlines()[-1])
    for f in ("input_hash", "retrieval_hits", "prompt_version", "model_id", "schema_result", "confidence", "action", "principal"):
        assert rec[f] not in (None, ""), f
    assert rec["principal"] == "svc:test" and rec["retrieval_hits"] == ["K1"]
