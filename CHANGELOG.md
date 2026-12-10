# Changelog

## 0.2.0 — 2026-12-10

- Review console (`make ui`): paste a GitHub PR link; fetches the PR with `gh`, checks out the head
  commit, runs R1–R10, pins findings to diff lines, shows the LLM review and the receipt.

## 0.1.0 — 2026-12-10

- Claude Code skill `compliance-review` with ten deterministic harness rules (R1–R10).
- `run_checks.py`: full-scan, git-range and patch-file modes; JSON receipts per review.
- LLM review gated behind the deterministic checks; `record_review.py` attaches it to the receipt.
- Deterministic mock reviewer so the demo and CI run with no model or API key.
- Synthetic sample pipeline (knife policy, mock model cascade, 60 golden cases).
- GitHub Action running the same checks on every PR; PR template for R9.
- Demo PRs: one that breaks R3/R4/R6, one that passes.
