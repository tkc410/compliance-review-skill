"""R1: prompts are model-agnostic and declare + pass every model in the cascade."""
from __future__ import annotations

import json
import re

from .common import Context, Finding, front_matter

RULE = "R1"
TITLE = "Prompts are model-agnostic and pass every model in the cascade"

# Chat-template tokens and vendor-specific syntax that tie a prompt to one model family.
MODEL_SPECIFIC = re.compile(
    r"<\|im_start\|>|<\|im_end\|>|<\|eot_id\|>|<\|start_header_id\|>|\[INST\]|\[/INST\]|<<SYS>>|"
    r"<start_of_turn>|<end_of_turn>|^\s*(Human|Assistant):|<\|system\|>|<\|user\|>"
)


def run(ctx: Context) -> list[Finding]:
    findings: list[Finding] = []
    cascade = [m["id"] for m in (ctx.yaml("config/models.yaml") or {}).get("cascade", [])]
    for path in ctx.files("prompts/*.md"):
        rel = ctx.rel(path)
        meta, body, start = front_matter(path)
        for n, line in enumerate(body.splitlines(), start):
            if MODEL_SPECIFIC.search(line):
                findings.append(Finding(ctx.show(rel), n, "model-specific prompt syntax",
                                        "Remove chat-template tokens; the runtime adapter adds them per model."))
        supported = meta.get("supported_models") or []
        if not supported:
            findings.append(Finding(ctx.show(rel), 1, "front matter has no supported_models",
                                    "Declare supported_models: [...] listing every model in config/models.yaml."))
            continue
        for model in cascade:
            if model not in supported:
                findings.append(Finding(ctx.show(rel), 1, f"cascade model {model!r} not in supported_models",
                                        "Add it and run the golden set against it, or remove it from the cascade."))
        results_rel = meta.get("eval_results")
        results_path = ctx.path(results_rel) if results_rel else None
        if not results_path or not results_path.exists():
            findings.append(Finding(ctx.show(rel), 1, "no eval_results file for this prompt",
                                    "Run the golden set (python -m pipeline.eval) and reference the file."))
            continue
        models = json.loads(results_path.read_text()).get("models", {})
        for model in supported:
            if model not in models:
                findings.append(Finding(ctx.show(results_rel), 1, f"no eval result for supported model {model!r}",
                                        "Re-run the golden set for every supported model."))
    return findings
