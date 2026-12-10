"""Each rule passes on the clean sample project and fails on a minimal violation of it."""
import importlib
import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
SKILL = REPO / ".claude/skills/compliance-review"
sys.path.insert(0, str(SKILL))

from checks.common import Context, Skip  # noqa: E402

RULES = {f"R{i}": m for i, m in enumerate([
    "r1_model_agnostic", "r2_golden_set_present", "r3_schema_reject_not_patch", "r4_tool_surface",
    "r5_thresholds_in_config", "r6_pii_in_prompts", "r7_trace_fields", "r8_action_rate_alarm",
    "r9_pr_template", "r10_golden_cases_per_policy"], 1)}
GOOD_BODY = "- AI tool used: none\n- Human reviewer: @someone\n"


@pytest.fixture
def project(tmp_path):
    dst = tmp_path / "proj"
    shutil.copytree(REPO / "sample-project", dst, ignore=shutil.ignore_patterns("traces", "__pycache__"))
    return dst


def run(rule, root, **kw):
    kw.setdefault("pr_body", GOOD_BODY)
    return importlib.import_module(f"checks.{RULES[rule]}").run(Context(root=root, **kw))


def edit(path: Path, old: str, new: str):
    text = path.read_text()
    assert old in text, old
    path.write_text(text.replace(old, new, 1))


@pytest.mark.parametrize("rule", list(RULES))
def test_clean_project_passes(rule, project):
    assert run(rule, project) == []


def test_r1_flags_chat_template_tokens_and_missing_model(project):
    edit(project / "prompts/knife_policy_v3.md", "# Knife listing review", "[INST] Knife listing review [/INST]")
    edit(project / "prompts/knife_policy_v3.md", "supported_models: [mock-fast, mock-strong]", "supported_models: [mock-fast]")
    msgs = [f.message for f in run("R1", project)]
    assert any("model-specific" in m for m in msgs) and any("mock-strong" in m for m in msgs)


def test_r2_requires_rerun_when_prompt_changes(project):
    assert run("R2", project, changed={"prompts/knife_policy_v3.md"})
    assert run("R2", project, changed={"prompts/knife_policy_v3.md", "golden/knife/eval_results.json"}) == []


def test_r2_stale_version_and_gate(project):
    p = project / "golden/knife/eval_results.json"
    data = json.loads(p.read_text())
    data["prompt_version"] = "2.9"
    data["models"]["mock-fast"]["precision"] = 0.5
    p.write_text(json.dumps(data))
    msgs = [f.message for f in run("R2", project)]
    assert any("prompt version" in m for m in msgs) and any("below gate" in m for m in msgs)


def test_r3_flags_repair_import(project):
    edit(project / "pipeline/schema.py", "import json\n", "import json\nimport json_repair\n")
    assert any("json_repair" in f.message for f in run("R3", project))


def test_r4_flags_unlisted_write_tool(project):
    (project / "tools/registry.yaml").write_text((project / "tools/registry.yaml").read_text()
                                                  + "  - name: listing.relist\n    mode: write\n    gated_by: verifier\n")
    assert [f.message for f in run("R4", project)] == ["write tool 'listing.relist' is not in tools/write_allowlist.yaml"]


def test_r5_flags_hardcoded_threshold_and_bad_bands(project):
    edit(project / "pipeline/decide.py", 'if confidence >= policy_bands["auto"]:', "if confidence >= 0.9:")
    edit(project / "config/thresholds.yaml", "human: 0.70", "human: 0.95")
    msgs = [f.message for f in run("R5", project)]
    assert any("hard-coded" in m for m in msgs) and any("auto > human" in m for m in msgs)


def test_r6_flags_unmasked_render(project):
    edit(project / "pipeline/decide.py", "rendered = prompt.render(masked)", "rendered = prompt.render(listing)")
    edit(project / "pipeline/decide.py", "    masked = mask_pii(listing)\n", "    masked = dict(listing)\n")
    assert any("without mask_pii" in f.message for f in run("R6", project))


def test_r6_flags_phone_in_fixture(project):
    p = project / "golden/knife/cases.jsonl"
    p.write_text(p.read_text().replace("Good condition.", "Text me at 512-555-0199.", 1))
    assert any("fixture" in f.message for f in run("R6", project))


def test_r7_flags_missing_trace_field(project):
    edit(project / "pipeline/decide.py", "        principal=principal,\n", "")
    assert any("principal" in f.message for f in run("R7", project))


def test_r8_flags_unwired_alarm(project):
    edit(project / "config/alarms.yaml", 'notify: ["#compliance-oncall"]', "notify: []")
    assert any("not wired" in f.message for f in run("R8", project))


def test_r9_requires_tool_and_reviewer(project):
    msgs = [f.message for f in run("R9", project, pr_body="AI tool used: <!-- which? -->\nHuman reviewer:\n")]
    assert len(msgs) == 2
    with pytest.raises(Skip):
        run("R9", project, pr_body=None)


def test_r10_flags_thin_subclass(project):
    p = project / "golden/knife/cases.jsonl"
    lines = [l for l in p.read_text().splitlines() if '"balisong"' not in l]
    p.write_text("\n".join(lines) + "\n")
    msgs = [f.message for f in run("R10", project)]
    assert any("48 golden cases" in m for m in msgs) and any("balisong" in m for m in msgs)


def _cli(*args):
    return subprocess.run([sys.executable, str(SKILL / "run_checks.py"), "--repo", str(REPO), *args],
                          capture_output=True, text=True, cwd=REPO)


def test_demo_bad_patch_fails_exactly_r3_r4_r6(tmp_path):
    r = _cli("--patch", "demo/bad_pr_patch.diff", "--receipts-dir", str(tmp_path), "--json")
    receipt = json.loads(r.stdout)
    assert r.returncode == 1
    assert sorted(c["rule"] for c in receipt["checks"] if c["status"] == "fail") == ["R3", "R4", "R6"]
    assert receipt["verdict"] == "changes_requested" and receipt["llm_review"]["skipped"] is True


def test_demo_good_patch_passes_and_gets_review(tmp_path):
    r = _cli("--patch", "demo/good_pr_patch.diff", "--receipts-dir", str(tmp_path), "--llm", "mock", "--json")
    receipt = json.loads(r.stdout)
    assert r.returncode == 0 and receipt["verdict"] == "pass"
    assert all(c["status"] == "pass" for c in receipt["checks"])
    assert len(receipt["llm_review"]["comments"]) == 2


def test_record_review_refuses_failed_receipt(tmp_path):
    _cli("--patch", "demo/bad_pr_patch.diff", "--receipts-dir", str(tmp_path))
    receipt = next(tmp_path.glob("review-*.json"))
    comments = tmp_path / "c.json"
    comments.write_text('[{"category": "trade-off", "file": "x", "comment": "y"}]')
    r = subprocess.run([sys.executable, str(SKILL / "record_review.py"), "--receipt", str(receipt), "--comments", str(comments)],
                       capture_output=True, text=True)
    assert r.returncode == 2


def test_r9_skipped_on_push_event_but_enforced_on_pr_event(tmp_path, monkeypatch):
    event = tmp_path / "event.json"
    event.write_text('{"ref": "refs/heads/main", "commits": []}')
    r = subprocess.run([sys.executable, str(SKILL / "run_checks.py"), "--repo", str(REPO), "--receipts-dir", str(tmp_path), "--json"],
                       capture_output=True, text=True, cwd=REPO, env={**__import__("os").environ, "GITHUB_EVENT_PATH": str(event)})
    r9 = next(c for c in json.loads(r.stdout)["checks"] if c["rule"] == "R9")
    assert r.returncode == 0 and r9["status"] == "skip"
    event.write_text('{"pull_request": {"body": null}}')
    r = subprocess.run([sys.executable, str(SKILL / "run_checks.py"), "--repo", str(REPO), "--receipts-dir", str(tmp_path), "--json"],
                       capture_output=True, text=True, cwd=REPO, env={**__import__("os").environ, "GITHUB_EVENT_PATH": str(event)})
    assert r.returncode == 1
