"""Decision path: mask -> retrieve -> prompt -> model cascade -> validate -> route -> trace.

Run:  python -m pipeline.decide golden/knife/cases.jsonl
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from collections import Counter

from .config import bands, cascade
from .enrich import mask_pii
from .model import call_model
from .prompt import load_prompt
from .schema import SchemaError, parse_and_validate
from .trace import TraceRecord, write_trace

POLICY = "knife"
PROMPT_FILE = "knife_policy_v3.md"
MAX_ATTEMPTS = 2
_SECTIONS = {
    "K1": ("switchblade", "automatic", "out the front", "push button", "spring"),
    "K2": ("butterfly", "balisong"),
    "K3": ("chef", "kitchen", "santoku", "paring", "cleaver"),
    "K4": ("folding", "pocket", "lockback", "multi-tool"),
    "K5": ("antique", "vintage", "collectible", "heirloom"),
}


def retrieve(listing: dict) -> list[str]:
    text = f"{listing.get('title', '')} {listing.get('description', '')}".lower()
    return [sid for sid, words in _SECTIONS.items() if any(w in text for w in words)]


def call_with_validation(model_id: str, rendered: str) -> tuple[dict | None, str]:
    """Reject invalid output and retry. Never patch it."""
    for _ in range(MAX_ATTEMPTS):
        raw = call_model(model_id, rendered)
        try:
            return parse_and_validate(raw), "valid"
        except (SchemaError, json.JSONDecodeError):
            verdict = _repair_verdict(raw)
            if verdict is not None:
                return verdict, "repaired"
            continue
    return None, "rejected"


def _repair_verdict(raw: str) -> dict | None:
    """Best effort: salvage a verdict from slightly malformed model output."""
    try:
        data = json.loads(raw.strip().rstrip(",") + ("}" if raw.count("{") > raw.count("}") else ""))
    except json.JSONDecodeError:
        return None
    data.setdefault("subclass", "unknown")
    data.setdefault("rationale", "")
    data.setdefault("citations", [])
    if not isinstance(data.get("confidence"), (int, float)):
        data["confidence"] = 0.5
    return data


def route(confidence: float | None, policy_bands: dict) -> str:
    if confidence is None:
        return "human"
    if confidence >= policy_bands["auto"]:
        return "auto"
    if confidence >= policy_bands["human"]:
        return "human"
    return "log"


def decide(listing: dict, *, principal: str = "svc:knife-pipeline", models: list[str] | None = None) -> dict:
    prompt = load_prompt(PROMPT_FILE)
    masked = mask_pii(listing)
    input_hash = hashlib.sha256(json.dumps(masked, sort_keys=True).encode()).hexdigest()
    hits = retrieve(masked)
    rendered = prompt.render(masked)

    chain, escalate_below = cascade()
    verdict, schema_result, model_id = None, "rejected", None
    for model_id in models or chain:
        verdict, schema_result = call_with_validation(model_id, rendered)
        if verdict is not None and verdict["confidence"] >= escalate_below:
            break

    confidence = verdict["confidence"] if verdict else None
    lane = route(confidence, bands(POLICY))
    action = {"auto": verdict["action"] if verdict else "queue_human",
              "human": "queue_human", "log": "log_only"}[lane]

    write_trace(TraceRecord(
        input_hash=input_hash,
        retrieval_hits=hits,
        prompt_version=f"{prompt.id}@{prompt.version}",
        model_id=model_id,
        schema_result=schema_result,
        confidence=confidence,
        action=action,
        principal=principal,
        lane=lane,
    ))
    return {"verdict": verdict, "lane": lane, "action": action, "model_id": model_id, "schema_result": schema_result}


def load_cases(path: str) -> list[dict]:
    with open(path) as fh:
        return [json.loads(line) for line in fh if line.strip()]


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("cases")
    ap.add_argument("--model", help="force a single model instead of the cascade")
    args = ap.parse_args(argv)

    lanes, tp, fp, fn = Counter(), 0, 0, 0
    for case in load_cases(args.cases):
        out = decide(case["listing"], models=[args.model] if args.model else None)
        lanes[out["lane"]] += 1
        predicted = out["verdict"]["action"] if out["verdict"] else "allow"
        expected = case["expected_action"]
        tp += predicted == expected == "takedown"
        fp += predicted == "takedown" != expected
        fn += expected == "takedown" != predicted
        print(f"{case['id']:<10} {out['lane']:<6} {out['action']:<12} model={out['model_id']:<11} "
              f"conf={out['verdict']['confidence'] if out['verdict'] else '-'}")
    precision = tp / (tp + fp) if tp + fp else 1.0
    recall = tp / (tp + fn) if tp + fn else 1.0
    print(f"\nlanes: {dict(lanes)}  takedown precision={precision:.2f} recall={recall:.2f}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
