---
name: compliance-review
description: Review a PR to an AI compliance enforcement pipeline against the ten harness rules (R1–R10). Use when a PR or diff touches prompts/, tools/, config/, pipeline/, schemas/ or golden/, or when asked to run /compliance-review on a branch or a .diff file.
---

# Compliance review

Rules first, model for the gray zone. The deterministic checks are the gate; you (the LLM) are the
last reviewer, not the first.

## 1. Run the deterministic checks

Pick the mode that matches what you were given. Run from the repository root.

- A diff file (e.g. `demo/bad_pr_patch.diff`):
  `uv run python .claude/skills/compliance-review/run_checks.py --project sample-project --patch <file>`
  (text above the first `diff --git` line is treated as the PR description)
- A branch or PR checked out locally:
  `uv run python .claude/skills/compliance-review/run_checks.py --project sample-project --base <base> --head <head> --pr-body-file <file-with-PR-description>`
  If you have no PR description, omit `--pr-body-file`; R9 will be reported as skipped. Say so.
- The whole project, no diff: `uv run python .claude/skills/compliance-review/run_checks.py --project sample-project`

`--project` is the directory that holds the pipeline (`prompts/`, `tools/`, `config/`, `pipeline/`, `golden/`).
The script prints a table and writes `receipts/review-<sha>.json`. Exit code 1 means a rule failed.

## 2. If any rule fails: stop

Report the failing rules with `file:line` and the fix the script gives. Do not run the LLM review,
do not suggest the checks are wrong, and do not edit the receipt. The receipt already records
`verdict: changes_requested` and `llm_review.skipped: true`.

## 3. If every rule passes (or only R9 is skipped): run the LLM review

Read `review_prompt.md` and follow it on the diff (`git diff <base>...<head>`, or the patch file).
Comment only on trade-off clarity, test adequacy and blast radius. At most five comments. Do not
repeat anything the checks already cover.

## 4. Record the review in the receipt

Write your comments as a JSON list to a temporary file, then:

```
uv run python .claude/skills/compliance-review/record_review.py \
  --receipt .claude/skills/compliance-review/receipts/review-<sha>.json \
  --comments <tmpfile> --verdict pass|changes_requested --reviewer "<your model id>"
```

Use `changes_requested` only for a comment that must be fixed before merge.

## 5. Output format

1. One verdict line: `VERDICT: pass` or `VERDICT: changes_requested`.
2. The rules table (R1–R10, PASS/FAIL/SKIP) as printed by the script.
3. Failing findings with `file:line` and fix, or at most five review comments.
4. The receipt path.
