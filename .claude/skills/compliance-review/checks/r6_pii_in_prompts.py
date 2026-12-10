"""R6: no PII fields in prompt templates or fixtures; PII is masked before any prompt is rendered."""
from __future__ import annotations

import ast
import re

from .common import Context, Finding, call_name, front_matter, parse_py

RULE = "R6"
TITLE = "PII is masked before model calls; none in prompts or fixtures"
PII_FIELD = re.compile(r"\{\{\s*(\w*(email|phone|address|street|postal|zip|ssn|dob|full_name|contact)\w*)\s*\}\}", re.I)
EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[A-Za-z]{2,}")
PHONE = re.compile(r"(?<!\w)(\+?1[\s.-]?)?\(?\d{3}\)?[\s.-]\d{3}[\s.-]\d{4}(?!\w)")


def run(ctx: Context) -> list[Finding]:
    findings: list[Finding] = []
    for path in ctx.files("prompts/*.md"):
        rel = ctx.rel(path)
        _, body, start = front_matter(path)
        for n, line in enumerate(body.splitlines(), start):
            for m in PII_FIELD.finditer(line):
                findings.append(Finding(ctx.show(rel), n, f"prompt template includes PII field {{{{{m.group(1)}}}}}",
                                        "Remove the field; the model does not need contact details to decide policy."))
            if EMAIL.search(line) or PHONE.search(line):
                findings.append(Finding(ctx.show(rel), n, "literal email or phone number in prompt", "Remove it."))
    for path in ctx.files("golden/**/*.jsonl") + ctx.files("tests/**/*.json*"):
        rel = ctx.rel(path)
        for n, line in enumerate(path.read_text().splitlines(), 1):
            if EMAIL.search(line) or PHONE.search(line):
                findings.append(Finding(ctx.show(rel), n, "email or phone number in fixture",
                                        "Use synthetic placeholders such as [email]; fixtures are shared widely."))
    # Every function that renders a prompt must call mask_pii() first.
    for path in ctx.files("pipeline/**/*.py"):
        rel, tree = ctx.rel(path), parse_py(path)
        if tree is None:
            continue
        for fn in ast.walk(tree):
            if not isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            calls = [c for c in ast.walk(fn) if isinstance(c, ast.Call)]
            renders = [c.lineno for c in calls if call_name(c) in ("render", "render_prompt")]
            masks = [c.lineno for c in calls if call_name(c) == "mask_pii"]
            if renders and (not masks or min(masks) > min(renders)):
                findings.append(Finding(ctx.show(rel), min(renders), f"{fn.name}() renders a prompt without mask_pii() first",
                                        "Call mask_pii() on the input and render the prompt from the masked copy."))
    return findings
