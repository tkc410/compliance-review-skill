"""R7: every decision writes a trace record with all audit fields populated."""
from __future__ import annotations

import ast

from .common import Context, Finding, call_name, parse_py

RULE = "R7"
TITLE = "Every decision writes a complete trace record"
REQUIRED = ["input_hash", "retrieval_hits", "prompt_version", "model_id",
            "schema_result", "confidence", "action", "principal"]
FIX = f"Construct TraceRecord with all of: {', '.join(REQUIRED)}."


def run(ctx: Context) -> list[Finding]:
    findings: list[Finding] = []
    decision_files = 0
    for path in ctx.files("pipeline/**/*.py"):
        rel, tree = ctx.rel(path), parse_py(path)
        if tree is None or path.name == "trace.py":
            continue
        for fn in ast.walk(tree):
            if not isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            calls = [c for c in ast.walk(fn) if isinstance(c, ast.Call)]
            if not any(call_name(c) in ("call_with_validation", "call_model") for c in calls):
                continue
            if fn.name in ("call_with_validation",):   # the model wrapper itself is not a decision
                continue
            decision_files += 1
            traces = [c for c in calls if call_name(c) == "TraceRecord"]
            if not traces:
                findings.append(Finding(ctx.show(rel), fn.lineno, f"{fn.name}() makes a decision but writes no TraceRecord", FIX))
            for c in traces:
                if any(k.arg is None for k in c.keywords):
                    findings.append(Finding(ctx.show(rel), c.lineno, "TraceRecord built from **kwargs; fields cannot be verified", FIX))
                    continue
                given = {k.arg: k.value for k in c.keywords}
                missing = [f for f in REQUIRED if f not in given]
                empty = [f for f in REQUIRED if f in given and isinstance(given[f], ast.Constant) and given[f].value in (None, "")]
                if missing:
                    findings.append(Finding(ctx.show(rel), c.lineno, f"trace record missing {missing}", FIX))
                if empty:
                    findings.append(Finding(ctx.show(rel), c.lineno, f"trace fields set to empty constants: {empty}", FIX))
    if decision_files == 0 and ctx.files("pipeline/**/*.py"):
        findings.append(Finding(ctx.show("pipeline/"), 1, "no decision path found (no function calls the model)",
                                "Keep model calls in pipeline/ so the trace check can see them."))
    return findings
