"""R10: each policy has at least 50 golden cases with coverage for every subclass."""
from __future__ import annotations

import json
from collections import Counter

from .common import Context, Finding, front_matter

RULE = "R10"
TITLE = "Each policy has >= 50 golden cases covering every subclass"
MIN_CASES = 50
MIN_PER_SUBCLASS = 5


def run(ctx: Context) -> list[Finding]:
    findings: list[Finding] = []
    for path in ctx.files("prompts/*.md"):
        meta, _, _ = front_matter(path)
        policy = meta.get("policy")
        if not policy:
            findings.append(Finding(ctx.show(ctx.rel(path)), 1, "prompt does not declare its policy", "Add policy: <name> to the front matter."))
            continue
        rel = f"golden/{policy}/cases.jsonl"
        gp = ctx.path(rel)
        if not gp.exists():
            findings.append(Finding(ctx.show(rel), 1, f"policy {policy!r} has no golden set",
                                    f"Add at least {MIN_CASES} labelled cases before this policy goes live."))
            continue
        cases = [json.loads(l) for l in gp.read_text().splitlines() if l.strip()]
        if len(cases) < MIN_CASES:
            findings.append(Finding(ctx.show(rel), 1, f"{len(cases)} golden cases; need at least {MIN_CASES}", "Add labelled cases."))
        counts = Counter(c.get("subclass") for c in cases)
        declared = meta.get("subclasses") or []
        for sub in declared:
            if counts[sub] < MIN_PER_SUBCLASS:
                findings.append(Finding(ctx.show(rel), 1, f"subclass {sub!r} has {counts[sub]} cases; need {MIN_PER_SUBCLASS}",
                                        "Add cases for this subclass."))
        for sub in sorted(set(counts) - set(declared)):
            findings.append(Finding(ctx.show(rel), 1, f"cases use undeclared subclass {sub!r}",
                                    "Declare it in the prompt front matter or relabel the cases."))
    return findings
