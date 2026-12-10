#!/usr/bin/env python3
"""Attach the LLM review to a receipt written by run_checks.py and set the final verdict.

  record_review.py --receipt receipts/review-<sha>.json --comments review.json [--verdict pass|changes_requested]

review.json is a JSON list of {"category", "file", "line"?, "comment"} (at most five).
Refuses to record a review on a receipt whose deterministic checks failed.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

CATEGORIES = {"trade-off", "test-adequacy", "blast-radius"}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--receipt", required=True)
    ap.add_argument("--comments", required=True)
    ap.add_argument("--verdict", choices=["pass", "changes_requested"], default="pass")
    ap.add_argument("--reviewer", default=os.environ.get("COMPLIANCE_REVIEW_MODEL", "claude-code"))
    args = ap.parse_args(argv)

    path = Path(args.receipt)
    receipt = json.loads(path.read_text())
    if any(c["status"] == "fail" for c in receipt["checks"]):
        print("refusing: deterministic checks failed; fix them before the LLM review", file=sys.stderr)
        return 2
    comments = json.loads(Path(args.comments).read_text())
    if not isinstance(comments, list) or len(comments) > 5:
        print("comments must be a JSON list of at most five items", file=sys.stderr)
        return 2
    for c in comments:
        if c.get("category") not in CATEGORIES or not c.get("comment"):
            print(f"bad comment (category must be one of {sorted(CATEGORIES)}): {c}", file=sys.stderr)
            return 2
    receipt["llm_review"] = {"reviewer": args.reviewer, "comments": comments}
    receipt["verdict"] = args.verdict
    path.write_text(json.dumps(receipt, indent=2) + "\n")
    print(f"VERDICT: {args.verdict}  ({len(comments)} review comments)  receipt: {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
