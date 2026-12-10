"""R5: confidence routing thresholds live in config with three ordered bands (auto/human/log)."""
from __future__ import annotations

import ast
import re

from .common import Context, Finding, line_of, names_in, parse_py

RULE = "R5"
TITLE = "Routing thresholds live in config with auto/human/log bands"
SCORE_NAMES = re.compile(r"confidence|conf|score|prob", re.I)
THRESHOLD_NAMES = re.compile(r"threshold|cutoff|band|auto_min|human_min", re.I)
FIX = "Read the number from config/thresholds.yaml (the business owns the dial)."


def _is_num(node: ast.AST) -> bool:
    return isinstance(node, ast.Constant) and isinstance(node.value, float)


def run(ctx: Context) -> list[Finding]:
    findings: list[Finding] = []
    rel = "config/thresholds.yaml"
    cfg = ctx.yaml(rel)
    if cfg is None:
        findings.append(Finding(ctx.show(rel), 1, "no thresholds config", "Create config/thresholds.yaml with auto/human/log per policy."))
    else:
        for policy, bands in (cfg.get("policies") or {}).items():
            line = line_of(ctx.path(rel), f"{policy}:")
            missing = [b for b in ("auto", "human", "log") if not isinstance((bands or {}).get(b), (int, float))]
            if missing:
                findings.append(Finding(ctx.show(rel), line, f"{policy}: missing band(s) {missing}",
                                        "Every policy needs numeric auto, human and log thresholds."))
                continue
            if not (1 >= bands["auto"] > bands["human"] > bands["log"] >= 0):
                findings.append(Finding(ctx.show(rel), line, f"{policy}: bands must satisfy 1 >= auto > human > log >= 0",
                                        "Fix the ordering."))
    for path in ctx.files("pipeline/**/*.py"):
        prel, tree = ctx.rel(path), parse_py(path)
        if tree is None:
            continue
        for node in ast.walk(tree):
            if isinstance(node, ast.Compare):
                sides = [node.left, *node.comparators]
                if any(_is_num(s) for s in sides) and any(
                        SCORE_NAMES.search(n) for s in sides if not _is_num(s) for n in names_in(s)):
                    findings.append(Finding(ctx.show(prel), node.lineno, "confidence compared against a hard-coded number", FIX))
            elif isinstance(node, ast.Assign) and _is_num(node.value):
                for t in node.targets:
                    if isinstance(t, ast.Name) and THRESHOLD_NAMES.search(t.id):
                        findings.append(Finding(ctx.show(prel), node.lineno, f"threshold {t.id} hard-coded in code", FIX))
    return findings
