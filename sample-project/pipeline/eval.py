"""Golden-set regression: run every supported model on the golden set and write the result file
that rule R2 requires in any PR that changes a prompt, threshold or rule.

Run:  python -m pipeline.eval            (writes golden/knife/eval_results.json)
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
from collections import defaultdict

from .config import ROOT
from .decide import PROMPT_FILE, decide, load_cases
from .prompt import load_prompt


def score(model_id: str, cases: list[dict]) -> dict:
    tp = fp = fn = 0
    per_sub: dict[str, dict] = defaultdict(lambda: {"n": 0, "correct": 0})
    for case in cases:
        out = decide(case["listing"], principal="svc:eval", models=[model_id])
        predicted = out["verdict"]["action"] if out["verdict"] else "allow"
        expected = case["expected_action"]
        tp += predicted == expected == "takedown"
        fp += predicted == "takedown" != expected
        fn += expected == "takedown" != predicted
        per_sub[case["subclass"]]["n"] += 1
        per_sub[case["subclass"]]["correct"] += predicted == expected
    return {
        "n": len(cases),
        "precision": round(tp / (tp + fp), 4) if tp + fp else 1.0,
        "recall": round(tp / (tp + fn), 4) if tp + fn else 1.0,
        "per_subclass_accuracy": {k: round(v["correct"] / v["n"], 4) for k, v in sorted(per_sub.items())},
    }


def main() -> int:
    prompt = load_prompt(PROMPT_FILE)
    policy = prompt.meta["policy"]
    cases = load_cases(ROOT / "golden" / policy / "cases.jsonl")
    os.environ.setdefault("TRACE_DIR", tempfile.mkdtemp(prefix="eval-traces-"))
    results = {
        "prompt_id": prompt.id,
        "prompt_version": prompt.version,
        "golden_set": f"golden/{policy}/cases.jsonl",
        "models": {m: score(m, cases) for m in prompt.meta["supported_models"]},
    }
    out = ROOT / prompt.meta["eval_results"]
    out.write_text(json.dumps(results, indent=2) + "\n")
    for m, r in results["models"].items():
        print(f"{m:<12} precision={r['precision']:.2f} recall={r['recall']:.2f} n={r['n']}")
    print(f"wrote {out.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
