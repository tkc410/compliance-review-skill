#!/usr/bin/env python3
"""Run the ten harness rules (R1-R10) against a compliance pipeline and write a receipt.

Modes
  full scan     run_checks.py --project sample-project
  git range     run_checks.py --project sample-project --base origin/main --head HEAD
  patch file    run_checks.py --project sample-project --patch demo/bad_pr_patch.diff
                (applied to a temporary copy; text before the first 'diff --git' is the PR description)

The LLM review runs only after every deterministic check passes:
  --llm none   (default) stop at the gate; verdict 'pending_llm_review' -> Claude reviews, then record_review.py
  --llm mock   deterministic stand-in reviewer, for demos and CI without a model

Exit code: 1 if any rule fails, else 0.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from checks.common import Context, Skip  # noqa: E402

CHECK_MODULES = [
    "r1_model_agnostic", "r2_golden_set_present", "r3_schema_reject_not_patch", "r4_tool_surface",
    "r5_thresholds_in_config", "r6_pii_in_prompts", "r7_trace_fields", "r8_action_rate_alarm",
    "r9_pr_template", "r10_golden_cases_per_policy",
]
DIFF_FILE = re.compile(r"^diff --git a/(\S+) b/(\S+)", re.M)


def git(repo: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True, text=True).stdout


def run_all(ctx: Context) -> list[dict]:
    results = []
    for name in CHECK_MODULES:
        mod = importlib.import_module(f"checks.{name}")
        try:
            findings = mod.run(ctx)
            status = "fail" if findings else "pass"
            entry = {"rule": mod.RULE, "title": mod.TITLE, "status": status, "findings": [f.as_dict() for f in findings]}
        except Skip as why:
            entry = {"rule": mod.RULE, "title": mod.TITLE, "status": "skip", "findings": [], "note": str(why)}
        except Exception as err:  # a crashing check is a failing check
            entry = {"rule": mod.RULE, "title": mod.TITLE, "status": "fail",
                     "findings": [{"file": "-", "line": 0, "message": f"check crashed: {err!r}", "fix": "Fix the check or the input."}]}
        results.append(entry)
    return results


def changed_in_project(paths: set[str], project: str) -> set[str]:
    prefix = project.rstrip("/") + "/" if project not in ("", ".") else ""
    return {p[len(prefix):] for p in paths if p.startswith(prefix)}


def pr_body_from_ci() -> str | None:
    event = os.environ.get("GITHUB_EVENT_PATH")
    if event and Path(event).exists():
        pr = json.loads(Path(event).read_text()).get("pull_request")
        if pr is not None:  # push and other events carry no PR description: R9 is skipped, not failed
            return pr.get("body") or ""
    return None


def render(results: list[dict], verdict: str, llm_review: dict | None, receipt: Path) -> str:
    out = [f"VERDICT: {verdict}", "", "| Rule | Status | Check |", "|---|---|---|"]
    out += [f"| {r['rule']} | {r['status'].upper()} | {r['title']} |" for r in results]
    failing = [r for r in results if r["status"] == "fail"]
    if failing:
        out += ["", "Failing rules (LLM review not run):"]
        for r in failing:
            for f in r["findings"]:
                out.append(f"  {r['rule']}  {f['file']}:{f['line']}  {f['message']}\n        fix: {f['fix']}")
    for r in results:
        if r["status"] == "skip":
            out.append(f"\n  {r['rule']} skipped: {r.get('note', '')}")
    if llm_review and llm_review.get("comments"):
        out += ["", f"LLM review ({llm_review['reviewer']}):"]
        for c in llm_review["comments"]:
            out.append(f"  - [{c['category']}] {c['file']}: {c['comment']}")
    out += ["", f"receipt: {receipt}"]
    return "\n".join(out)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Run harness rules R1-R10 and write a review receipt.")
    ap.add_argument("--repo", default=".", help="repository root (default: cwd)")
    ap.add_argument("--project", default="sample-project", help="pipeline directory inside the repo")
    ap.add_argument("--base")
    ap.add_argument("--head")
    ap.add_argument("--patch", help="unified diff to apply to a temporary copy before checking")
    ap.add_argument("--pr-body-file")
    ap.add_argument("--llm", choices=["none", "mock"], default="none")
    ap.add_argument("--receipts-dir", default=str(HERE / "receipts"))
    ap.add_argument("--json", action="store_true", help="print the receipt JSON instead of the table")
    args = ap.parse_args(argv)

    repo = Path(args.repo).resolve()
    tmp = None
    changed, diff_text, pr_body, sha, source = None, "", None, None, {"mode": "full-scan"}

    if args.patch:
        diff_text = Path(args.patch).read_text()
        first = diff_text.find("diff --git")
        pr_body = diff_text[:first].strip() if first > 0 else None
        tmp = Path(tempfile.mkdtemp(prefix="compliance-review-"))
        shutil.copytree(repo, tmp / "repo", ignore=shutil.ignore_patterns(".git", ".venv", "__pycache__", "traces"))
        work = tmp / "repo"
        subprocess.run(["git", "apply", "--whitespace=nowarn", str(Path(args.patch).resolve())],
                       cwd=work, check=True, capture_output=True, text=True)
        changed = changed_in_project({b for _, b in DIFF_FILE.findall(diff_text)}, args.project)
        sha = hashlib.sha256(diff_text.encode()).hexdigest()[:12]
        source = {"mode": "patch", "patch": args.patch}
    elif args.base:
        head = args.head or "HEAD"
        diff_text = git(repo, "diff", f"{args.base}...{head}")
        changed = changed_in_project(set(git(repo, "diff", "--name-only", f"{args.base}...{head}").split()), args.project)
        sha = git(repo, "rev-parse", "--short=12", head).strip()
        source = {"mode": "git", "base": args.base, "head": head}
        work = repo
    else:
        work = repo
        try:
            sha = "scan-" + git(repo, "rev-parse", "--short=12", "HEAD").strip()
        except Exception:
            sha = "scan-" + datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S")

    if args.pr_body_file:
        pr_body = Path(args.pr_body_file).read_text()
    elif pr_body is None:
        pr_body = pr_body_from_ci()

    prefix = "" if args.project in ("", ".") else args.project.rstrip("/") + "/"
    ctx = Context(root=work / args.project, changed=changed, pr_body=pr_body, diff_text=diff_text, display_prefix=prefix)
    try:
        results = run_all(ctx)
    finally:
        if tmp:
            shutil.rmtree(tmp, ignore_errors=True)

    failed = any(r["status"] == "fail" for r in results)
    if failed:
        llm_review = {"skipped": True, "reason": "deterministic checks failed; the LLM is the last reviewer, not the first"}
        verdict = "changes_requested"
    elif args.llm == "mock":
        from mock_review import review
        llm_review = review(changed, diff_text)
        verdict = "pass"
    else:
        llm_review = None
        verdict = "pending_llm_review"

    receipts = Path(args.receipts_dir)
    receipts.mkdir(parents=True, exist_ok=True)
    receipt_path = receipts / f"review-{sha}.json"
    receipt = {
        "schema": "compliance-review/receipt@1",
        "sha": sha,
        "source": source,
        "project": args.project,
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "changed_files": sorted(changed) if changed is not None else None,
        "checks": results,
        "llm_review": llm_review,
        "verdict": verdict,
        "reviewer_principal": os.environ.get("COMPLIANCE_REVIEW_PRINCIPAL", "claude-code:compliance-review"),
    }
    receipt_path.write_text(json.dumps(receipt, indent=2) + "\n")
    try:
        shown = receipt_path.relative_to(Path.cwd())
    except ValueError:
        shown = receipt_path
    print(json.dumps(receipt, indent=2) if args.json else render(results, verdict, llm_review, shown))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
