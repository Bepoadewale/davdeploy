# ticket699 — record hosted Nova runs as a replay corpus with a per-version report

PR: https://github.com/Bepoadewale/davdeploy/pull/699
Branch: `feat/nova-hosted-run-corpus`

## Problem / goal

`tests/fixtures/planner_benchmark.json` has three synthetic cases. The real evidence of how Nova Terraform generation behaves is spread through prose in `docs/test/` and `docs/tickets/`: dozens of hosted runs, each with prompt version, attempts, tokens and sanitized failure classes. None of it is checked by tests, so a prompt or validator change cannot be compared with what hosted runs actually did, and PR #640 showed recorded feedback can silently stop being reported.

Goal: turn the hosted failures, starting with prompt versions v75 to v79, into a structured corpus that tests replay against current code, plus a report of success rate and cost per prompt version.

## Current repo state

- `main` at `4c56215` (PR #698 added `model_generation_report.py` and token prices).

## Research / references used

- Evidence files under `docs/test/` and `docs/tickets/`. Older evidence often names prompt versions by release number (for example "v114") rather than the prompt string; release and prompt numbers differ (release v114 ran prompt v112), so only the full `terraform-nova2-contract-vN` string is accepted.

## Work planned for the PR

- `scripts/nova_run_corpus.py`: extract runs that name a run ID, one full prompt version and an explicit failure; leave any value the prose does not state unambiguously null; `--update`, check and `--report` modes.
- `tests/fixtures/nova_hosted_runs.json`: 34 runs, prompt versions v10 to v113, including v75 to v79.
- `tests/test_nova_hosted_runs.py`: fixture matches the evidence; every recorded value appears in its source; every recorded failure class is still in the sanitizer allowlists; the report prices every run with complete tokens.
- Document the corpus in `docs/architecture/nova-2-lite.md` and require `--update` in `AGENTS.md` when evidence records a hosted run.

## Acceptance criteria

- [x] v75–v79 failures are in the corpus.
- [x] Tests fail if evidence gains a hosted run the corpus lacks, or if a recorded failure class stops being reportable.
- [x] Report runs: 34 runs across 34 prompt versions, 0 validated proposals.
- [ ] PR-head CI passes.

## Acceptance status

- Met: verified locally. Pending: PR-head CI.

## Tests / validation performed

- `.venv/bin/python scripts/nova_run_corpus.py --update`, then the check — 34 runs, current.
- `.venv/bin/python scripts/nova_run_corpus.py --report` — 34 runs, 0 successes; estimated cost about $0.05–0.06 per run since v79 at the PR #698 prices.
- `.venv/bin/python -m pytest -q` — 2487 passed (71 new).
- `make lint`, `.venv/bin/pyright` — passed.

## Evidence files produced

- `docs/tickets/ticket699.md`, `tests/fixtures/nova_hosted_runs.json`

## Boundaries

No model calls, no hosted request and no change to generation. Model inputs and outputs were never retained, so the corpus replays recorded outcomes and failure classes, not raw Nova responses. 87 run mentions were left out because their evidence does not name a full prompt version or an explicit outcome; they are not guessed.

## Follow-up work

- Before the next prompt change ships, run `--report` and compare the new version's hosted result with the corpus.
