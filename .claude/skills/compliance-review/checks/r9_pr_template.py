"""R9: the PR description names the AI tool used (or none) and the human reviewer."""
from __future__ import annotations

import re

from .common import Context, Finding, Skip

RULE = "R9"
TITLE = "PR names the AI tool used and the human reviewer"
AI_TOOL = re.compile(r"^\s*[-*]?\s*AI tool used:\s*(.*)$", re.I | re.M)
REVIEWER = re.compile(r"^\s*[-*]?\s*Human reviewer:\s*(.*)$", re.I | re.M)
HANDLE = re.compile(r"@[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})")


def _value(rx: re.Pattern, body: str) -> str:
    m = rx.search(body)
    if not m:
        return ""
    v = re.sub(r"<!--.*?-->", "", m.group(1)).strip()
    return "" if v.startswith("<") or v in ("", "_", "TBD", "?") else v


def run(ctx: Context) -> list[Finding]:
    if ctx.pr_body is None:
        raise Skip("no PR description supplied (pass --pr-body-file, or it is read from the diff header / CI event)")
    findings: list[Finding] = []
    if not _value(AI_TOOL, ctx.pr_body):
        findings.append(Finding("PR description", 1, "missing 'AI tool used:' (write 'none' if none)",
                                "Fill in the PR template: AI writes, humans own."))
    reviewer = _value(REVIEWER, ctx.pr_body)
    if not HANDLE.search(reviewer):
        findings.append(Finding("PR description", 1, "missing 'Human reviewer: @handle'",
                                "Name the person accountable for this change."))
    return findings
