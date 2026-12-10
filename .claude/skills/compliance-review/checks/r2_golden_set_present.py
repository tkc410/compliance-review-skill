"""R2: a prompt/threshold/rule change ships with a fresh golden-set result that meets the gate."""
from __future__ import annotations

import json

from .common import Context, Finding, front_matter

RULE = "R2"
TITLE = "Prompt/threshold/rule changes ship with a golden-set regression result"
GATED = ("prompts/", "config/thresholds.yaml", "config/models.yaml", "schemas/")


def run(ctx: Context) -> list[Finding]:
    findings: list[Finding] = []
    gate = ((ctx.yaml("config/eval.yaml") or {}).get("gate") or {})
    min_p, min_r = float(gate.get("min_precision", 0.85)), float(gate.get("min_recall", 0.0))
    gated_change = ctx.touched(*GATED)
    for path in ctx.files("prompts/*.md"):
        rel = ctx.rel(path)
        meta, _, _ = front_matter(path)
        results_rel = meta.get("eval_results")
        if not results_rel or not ctx.path(results_rel).exists():
            findings.append(Finding(ctx.show(rel), 1, "prompt has no golden-set result file",
                                    "Run python -m pipeline.eval and commit the result."))
            continue
        if ctx.changed is not None and gated_change and results_rel not in ctx.changed:
            findings.append(Finding(ctx.show(results_rel), 1,
                                    "prompt/threshold/rule changed but the golden-set result was not re-run in this PR",
                                    "Run python -m pipeline.eval and include the updated result file."))
        results = json.loads(ctx.path(results_rel).read_text())
        if str(results.get("prompt_version")) != str(meta.get("version")):
            findings.append(Finding(ctx.show(results_rel), 1,
                                    f"result is for prompt version {results.get('prompt_version')!r}, "
                                    f"prompt is {meta.get('version')!r}",
                                    "Re-run the golden set against the current prompt version."))
        for model, score in results.get("models", {}).items():
            if float(score.get("precision", 0)) < min_p:
                findings.append(Finding(ctx.show(results_rel), 1,
                                        f"{model}: precision {score.get('precision')} below gate {min_p}",
                                        "Fix the prompt or rules until the golden set passes; do not lower the gate in the same PR."))
            if float(score.get("recall", 0)) < min_r:
                findings.append(Finding(ctx.show(results_rel), 1,
                                        f"{model}: recall {score.get('recall')} below gate {min_r}",
                                        "Fix the prompt or rules until the golden set passes."))
    return findings
