# compliance-review-skill

**A Claude Code skill that reviews pull requests to an AI compliance enforcement pipeline.**
Ten harness rules run as deterministic checks outside the model. The LLM review runs only after
every check passes, and every review writes a receipt.

> Rules first, model for the gray zone. The LLM is the last reviewer, not the first.

![demo](demo/demo.gif) <!-- record with: vhs demo/demo.tape -->

## Run it (one command, no API key)

```bash
make demo     # needs uv (https://docs.astral.sh/uv/); installs pyyaml + pytest into .venv
```

That runs two pull requests against the bundled sample pipeline:

| PR | Result |
|---|---|
| `demo/bad_pr_patch.diff` | **changes_requested.** R3 (output repair path), R4 (write tool not allowlisted or verifier-gated), R6 (email field in the prompt). The LLM review does not run. |
| `demo/good_pr_patch.diff` | **pass.** All ten rules green; the reviewer leaves two comments (blast radius, trade-off); receipt written. |

Other commands: `make test` (39 tests), `make check` (full scan), `make pipeline`, `make eval`.

### Review console (paste a GitHub PR link)

```bash
make ui              # http://127.0.0.1:8765
```

Paste a pull-request link such as `https://github.com/owner/repo/pull/42`. The console fetches the PR
(using your `gh` login, so private repos work), checks out its head commit in a local cache, and runs
the same `run_checks.py` the skill and CI run. The PR description feeds R9. You see the ten rules
resolve, each finding pinned to its line in the diff, the LLM review (or why it was skipped), and the
receipt. The checks only parse files; nothing from the PR is executed. The two sample PRs in the
sidebar work offline.

### In Claude Code

Open the repo in `claude` and ask for `/compliance-review` on a diff or branch, e.g.
*"run /compliance-review on demo/bad_pr_patch.diff"*. Claude runs the checks, stops on any failure,
otherwise reviews the diff with [`review_prompt.md`](.claude/skills/compliance-review/review_prompt.md)
and records its comments in the receipt. See [`SKILL.md`](.claude/skills/compliance-review/SKILL.md).

## The ten rules

| # | Rule | Check type | Why |
|---|---|---|---|
| R1 | Prompts are model-agnostic, declare `supported_models`, and have results for every model in the cascade | deterministic + eval | A model switch must not silently change prompt behaviour |
| R2 | Any prompt/threshold/rule change ships with a fresh golden-set result that meets the gate | file presence + score parse | Gate before live |
| R3 | Model output is validated against a JSON Schema; on failure reject and retry, never patch | AST scan for repair paths | Silent repair hides drift |
| R4 | Tools are read-only by default; write tools are allowlisted and gated behind the verifier | tool-registry lint | Blast radius |
| R5 | Confidence thresholds live in config with three bands (auto / human / log) | config lint + AST scan | The business owns the dial |
| R6 | PII is masked before any model call; no contact fields in prompts or fixtures | regex + AST order check | Privacy |
| R7 | Every decision writes a trace: input hash, retrieval hits, prompt version, model id, schema result, confidence, action, principal | AST check of the decision path | The trace is the audit, not the chat log |
| R8 | Every policy has an action-rate alarm wired to someone | config lint | Catches wrong-direction drift |
| R9 | The PR names the AI tool used (or none) and the human reviewer | PR-description lint | AI writes, humans own |
| R10 | Each policy has ≥ 50 golden cases with coverage for every subclass | fixture count | Eval before scale |

## How it fits together

```
PR / diff ──▶ run_checks.py ──▶ R1 … R10 (deterministic, no model)
                   │
          any FAIL ┼──▶ verdict: changes_requested   (LLM review skipped)
                   │
          all PASS └──▶ LLM review (review_prompt.md: trade-offs, tests, blast radius, ≤ 5 comments)
                              │
                              ▼
                 receipts/review-<sha>.json   ◀── same checks gate every PR in CI (.github/workflows/review.yml)
```

### Receipt example (abridged)

```json
{
  "schema": "compliance-review/receipt@1",
  "sha": "f0c8f2efac4d",
  "source": {"mode": "patch", "patch": "demo/bad_pr_patch.diff"},
  "changed_files": ["golden/knife/eval_results.json", "pipeline/decide.py", "prompts/knife_policy_v3.md", "tools/registry.yaml"],
  "checks": [
    {"rule": "R3", "status": "fail", "findings": [
      {"file": "sample-project/pipeline/decide.py", "line": 51,
       "message": "output repair function _repair_verdict()",
       "fix": "On validation failure: reject, retry with the same prompt, then route to human. Delete the repair path."}]},
    {"rule": "R4", "status": "fail", "findings": ["…"]},
    {"rule": "R6", "status": "fail", "findings": ["…"]}
  ],
  "llm_review": {"skipped": true, "reason": "deterministic checks failed; the LLM is the last reviewer, not the first"},
  "verdict": "changes_requested",
  "reviewer_principal": "claude-code:compliance-review"
}
```

## Repo layout

```
.claude/skills/compliance-review/
  SKILL.md             when to run, steps, output format
  run_checks.py        runs R1–R10, writes receipts/review-<sha>.json
  checks/r*.py         one module per rule
  review_prompt.md     LLM review prompt (only after the checks pass)
  record_review.py     attaches the LLM review to the receipt
  mock_review.py       deterministic stand-in reviewer for demo/CI
sample-project/        a tiny synthetic compliance pipeline to review
  config/              thresholds (bands), alarms, model cascade, eval gate
  prompts/             versioned, model-agnostic prompt with front matter
  tools/               tool registry + write allowlist
  pipeline/            mask → retrieve → prompt → cascade → validate → route → trace
  golden/knife/        60 synthetic labelled cases + eval results
.github/               PR template (R9) and the CI workflow
demo/                  the two demo PRs and a VHS tape for the GIF
ui/                    local review console (stdlib server + one HTML page)
```

## Background

The rules come from building a policy-enforcement system for a large online marketplace, where
models decide whether listings break policy. The incidents behind them are the usual ones: a model
switch that changed prompt behaviour across a large batch of listings, output "repair" code that
hid drift, thresholds buried in code that the business could not see. This repo restates those
rules as code against a synthetic pipeline. No data, prompts or code from that system are included.

## What this is not

- Not production code. The sample pipeline is a toy that exists to be reviewed.
- Synthetic data only. The knife policy and all 60 golden cases are invented.
- Mock models by default. The "LLM review" in `make demo` is a deterministic stand-in;
  inside Claude Code, Claude does the real review.
- The checks are static and heuristic. They catch the patterns they look for, not every way to
  break a rule; they complement human review, they do not replace it.

## License

MIT
