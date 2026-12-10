"""Deterministic stand-in for the LLM review, so the demo and CI run with no model or API key.

It only looks at the three things review_prompt.md asks about (trade-off clarity, test adequacy,
blast radius) using simple signals from the diff. In Claude Code, Claude does the real review instead.
"""
from __future__ import annotations

import re


def review(changed: set[str] | None, diff_text: str) -> dict:
    changed = changed or set()
    comments: list[dict] = []
    new_tools = re.findall(r"^\+\s*-\s*name:\s*(\S+)", diff_text, re.M)
    if any(c.startswith("tools/") for c in changed) and new_tools:
        comments.append({"category": "blast-radius", "file": "tools/registry.yaml",
                         "comment": f"New tool(s) {', '.join(new_tools)} widen the mounted tool surface. "
                                    "Say which principals get them and confirm they are read-only in practice."})
    code_changed = any(c.startswith(("pipeline/", "prompts/")) for c in changed)
    if code_changed and not any(c.startswith("tests/") for c in changed):
        comments.append({"category": "test-adequacy", "file": "tests/",
                         "comment": "Behaviour changed but no unit test changed. The golden set covers the policy; "
                                    "add a focused test for the new path so a regression points at a line, not a score."})
    if any(c.startswith(("prompts/", "config/thresholds")) for c in changed):
        comments.append({"category": "trade-off", "file": "prompts/",
                         "comment": "State the expected change in takedown rate and in the human-queue share, "
                                    "so the action-rate alarm baseline can be checked after release."})
    return {"reviewer": "mock-reviewer (deterministic stand-in for the LLM review)", "comments": comments[:5]}
