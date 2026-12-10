"""R8: every policy has an action-rate alarm that is wired to someone."""
from __future__ import annotations

from .common import Context, Finding, front_matter

RULE = "R8"
TITLE = "Every policy has a wired action-rate alarm"


def run(ctx: Context) -> list[Finding]:
    findings: list[Finding] = []
    rel = "config/alarms.yaml"
    alarms = ((ctx.yaml(rel) or {}).get("alarms")) or {}
    policies = set(((ctx.yaml("config/thresholds.yaml") or {}).get("policies") or {}).keys())
    policies |= {front_matter(p)[0].get("policy") for p in ctx.files("prompts/*.md")} - {None}
    for policy in sorted(policies):
        a = alarms.get(policy)
        if not a:
            findings.append(Finding(ctx.show(rel), 1, f"policy {policy!r} has no action-rate alarm",
                                    f"Add alarms.{policy} with metric: action_rate, baseline, max_ratio and notify."))
            continue
        problems = []
        if a.get("metric") != "action_rate":
            problems.append("metric must be action_rate")
        if not isinstance(a.get("baseline"), (int, float)) or not 0 < a["baseline"] <= 1:
            problems.append("baseline must be a rate in (0, 1]")
        if not isinstance(a.get("max_ratio"), (int, float)) or a["max_ratio"] <= 1:
            problems.append("max_ratio must be > 1")
        if not a.get("notify"):
            problems.append("notify is empty (alarm is not wired)")
        for p in problems:
            findings.append(Finding(ctx.show(rel), 1, f"{policy}: {p}", "Fix the alarm definition."))
    return findings
