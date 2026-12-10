RUN := uv run python
CHECKS := $(RUN) .claude/skills/compliance-review/run_checks.py --project sample-project

.PHONY: test check demo demo-bad demo-good pipeline eval ui clean

test:            ## unit tests for the checks and the sample pipeline
	uv run pytest -q

check:           ## run R1-R10 on the whole sample project
	$(CHECKS)

demo-bad:        ## a PR that breaks R3, R4 and R6: gate fails, no LLM review
	-$(CHECKS) --patch demo/bad_pr_patch.diff

demo-good:       ## a clean PR: all green, (mock) LLM review, receipt written
	$(CHECKS) --patch demo/good_pr_patch.diff --llm mock

demo: demo-bad demo-good

pipeline:        ## run the sample pipeline over the golden set
	cd sample-project && $(RUN) -m pipeline.decide golden/knife/cases.jsonl

eval:            ## regenerate the golden-set result file
	cd sample-project && $(RUN) -m pipeline.eval

ui:              ## review console: paste a GitHub PR link -> http://127.0.0.1:8765
	$(RUN) ui/server.py

clean:
	rm -rf sample-project/traces .claude/skills/compliance-review/receipts/*.json
