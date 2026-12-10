"""R4: tools are read-only by default; write tools are allowlisted and gated by the verifier."""
from __future__ import annotations

from .common import Context, Finding, line_of

RULE = "R4"
TITLE = "Write tools are allowlisted and verifier-gated (read-only by default)"
MODES = {"read", "write"}


def run(ctx: Context) -> list[Finding]:
    findings: list[Finding] = []
    reg_rel, allow_rel = "tools/registry.yaml", "tools/write_allowlist.yaml"
    registry = ctx.yaml(reg_rel)
    if registry is None:
        return [Finding(ctx.show(reg_rel), 1, "no tool registry", "Declare every tool in tools/registry.yaml.")]
    allowlist = set(((ctx.yaml(allow_rel) or {}).get("write_tools")) or [])
    reg_path = ctx.path(reg_rel)
    names = set()
    for tool in registry.get("tools", []):
        name, mode = tool.get("name", "?"), tool.get("mode", "read")
        names.add(name)
        line = line_of(reg_path, f"name: {name}")
        if mode not in MODES:
            findings.append(Finding(ctx.show(reg_rel), line, f"{name}: unknown mode {mode!r}", "Use mode: read or mode: write."))
            continue
        if mode != "write":
            continue
        if name not in allowlist:
            findings.append(Finding(ctx.show(reg_rel), line, f"write tool {name!r} is not in {allow_rel}",
                                    f"Make it read-only, or add it to {allow_rel} in a separately reviewed change."))
        if tool.get("gated_by") != "verifier":
            findings.append(Finding(ctx.show(reg_rel), line, f"write tool {name!r} is not gated by the verifier",
                                    "Add gated_by: verifier so no write runs without an independent check."))
    for name in sorted(allowlist - names):
        findings.append(Finding(ctx.show(allow_rel), line_of(ctx.path(allow_rel), name),
                                f"allowlisted tool {name!r} is not in the registry", "Remove the stale allowlist entry."))
    return findings
