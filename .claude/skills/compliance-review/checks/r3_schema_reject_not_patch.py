"""R3: model output that fails schema validation is rejected and retried, never repaired."""
from __future__ import annotations

import ast
import re

from .common import Context, Finding, call_name, parse_py

RULE = "R3"
TITLE = "Invalid model output is rejected and retried, never patched"
REPAIR = re.compile(r"repair|fix_?(json|output|verdict)|patch_?(json|output|verdict)|coerce|salvage|heal|sanitize_output", re.I)
REPAIR_LIBS = {"json_repair", "demjson", "demjson3", "dirtyjson"}
VALIDATION_ERRORS = re.compile(r"SchemaError|ValidationError|JSONDecodeError")
FIX = "On validation failure: reject, retry with the same prompt, then route to human. Delete the repair path."


def _handler_types(h: ast.ExceptHandler) -> str:
    return ast.unparse(h.type) if h.type is not None else ""


def run(ctx: Context) -> list[Finding]:
    findings: list[Finding] = []
    for path in ctx.files("pipeline/**/*.py"):
        rel, tree = ctx.rel(path), parse_py(path)
        if tree is None:
            continue
        for node in ast.walk(tree):
            if isinstance(node, (ast.Import, ast.ImportFrom)):
                mods = [a.name for a in node.names] if isinstance(node, ast.Import) else [node.module or ""]
                for m in mods:
                    if m.split(".")[0] in REPAIR_LIBS:
                        findings.append(Finding(ctx.show(rel), node.lineno, f"imports JSON repair library {m!r}", FIX))
            elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and REPAIR.search(node.name):
                findings.append(Finding(ctx.show(rel), node.lineno, f"output repair function {node.name}()", FIX))
            elif isinstance(node, ast.ExceptHandler) and VALIDATION_ERRORS.search(_handler_types(node)):
                for sub in ast.walk(node):
                    if isinstance(sub, ast.Call) and (REPAIR.search(call_name(sub)) or call_name(sub) in ("replace", "sub", "setdefault")):
                        findings.append(Finding(ctx.show(rel), sub.lineno,
                                                f"validation failure handled by modifying output ({call_name(sub)}())", FIX))
                    elif isinstance(sub, (ast.Assign, ast.AugAssign)):
                        targets = sub.targets if isinstance(sub, ast.Assign) else [sub.target]
                        if any(isinstance(t, ast.Subscript) for t in targets):
                            findings.append(Finding(ctx.show(rel), sub.lineno,
                                                    "validation failure handled by writing fields into the output", FIX))
    return findings
