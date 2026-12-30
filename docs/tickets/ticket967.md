# ticket967 — execute required CI for the Nova container RC

PR: https://github.com/Bepoadewale/davdeploy/pull/967
Branch: codex/nova-container-rc-ci-retrigger

## Problem / goal

Run the repository's required CI against the completed Nova container release-candidate changes. PR #966's draft CI jobs were skipped and GitHub reported no checks for its final head, so this PR opens the same completed candidate as a ready PR to obtain the required hosted validation.

## Current repo state

- PR #966 contains the contract, test-fixture and documentation fixes for merged-main run `52725030274`.
- Its final head is `7608921697bdc427c62a1c5ff3063120b9c6b53e`; no check runs were attached to that commit after marking the draft ready and reopening it.
- No customer AWS resources or saved plan have been created by these code changes.

## Research / references used

- GitHub Actions CI workflow `.github/workflows/ci.yml`.
- PR #966 and merged-main failure run `52725030274`.
- `AGENTS.md` requires hosted CI for the active Nova customer workload path and prohibits local test suites for this goal.

## Work planned for the PR

- Carry forward the exact PR #966 implementation and verification report.
- Run the required full hosted CI on an opened, ready PR.
- Record the run and any failures before merge.

## Acceptance criteria

| Criterion | Status |
|---|---|
| The final candidate receives non-skipped hosted CI checks. | Pending. |
| CI passes, including Python, documentation, local-e2e, cloud contracts, policy, security and supply-chain checks. | Pending. |
| No local test suite or AWS mutation is performed. | Met. |

## Acceptance status

Pending hosted checks.

## Tests / validation performed

- `git diff --check` passed on the carried-forward implementation.
- No local test suite was run.
- Final hosted CI is pending.

## Evidence files produced

- `docs/tickets/ticket967.md`
- The implementation and evidence files are carried forward from PR #966.

## Boundaries

This PR does not create AWS resources, generate a customer plan, approve a plan, apply infrastructure or claim a workload acceptance gate.

## Follow-up work

Merge only after required hosted CI passes and the duplicate PR #966 is closed. Then run the same-commit AWS canary, followed by one protected plan and exact plan review.
