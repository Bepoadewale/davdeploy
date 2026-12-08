# ticket692 — stop the workflow test pinning a specific credentials action SHA

PR: https://github.com/Bepoadewale/davdeploy/pull/692
Branch: `fix/workflow-test-action-version`

## Problem / goal

PR #680 pinned every Action to a commit SHA and changed `tests/test_terraform_workflows.py` to count `configure-aws-credentials` by its exact v4.3.1 SHA. Dependabot PR #689 moves that action to v6.3.2, so the count became 0 and the `python` and `local-e2e` jobs failed. Every future version update of this action would break the same way.

Goal: the test checks the workflow's structure, and leaves versions to Dependabot. `tests/test_supply_chain.py` already enforces that every Action is pinned to a SHA.

## Current repo state

- `main` at `3ee2767`. Dependabot PR #689 fails only `tests/test_terraform_workflows.py::test_apply_invokes_and_verifies_release_migrations_after_saved_plan` (`assert 0 == 2`).

## Research / references used

- CI logs for PR #689 (`python` and `local-e2e` jobs).

## Work planned for the PR

- Count `uses: aws-actions/configure-aws-credentials@` without a specific SHA.

## Acceptance criteria

- [x] The test passes on `main` and on `main` merged with #689.
- [x] SHA pinning is still enforced by `tests/test_supply_chain.py`.
- [ ] PR-head CI passes.

## Acceptance status

- Met: test change, verified locally.
- Pending: PR-head CI.

## Tests / validation performed

- `.venv/bin/python -m pytest -q tests/test_terraform_workflows.py tests/test_supply_chain.py` — 10 passed on this branch, and 10 passed on `main` merged with #689 plus this change.

## Evidence files produced

- `docs/tickets/ticket692.md`

## Boundaries

Test only.

## Follow-up work

- Merge Dependabot PR #689 after it is rebased onto this change.
