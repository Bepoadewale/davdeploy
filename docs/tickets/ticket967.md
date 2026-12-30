# ticket967 — execute required CI for the Nova container RC

PR: https://github.com/Bepoadewale/davdeploy/pull/967
Branch: codex/nova-container-rc-ci-retrigger

## Problem / goal

Run the repository's required CI against the completed Nova container release-candidate changes. PR #966's draft CI jobs were skipped and GitHub reported no checks for its final head, so this PR opens the same completed candidate as a ready PR to obtain the required hosted validation.

## Current repo state

- PR #966 contains the contract, test-fixture and documentation fixes for merged-main run `52725030274`.
- Its final head is `7608921697bdc427c62a1c5ff3063120b9c6b53e`; no check runs were attached to that commit after marking the draft ready and reopening it.
- PR #967 was opened ready and updated; GitHub still reports no check runs for its head. Repository Actions are enabled, and GitHub Status reports Actions operational, so no repo-level disablement or current public outage explains the missing run.
- No customer AWS resources or saved plan have been created by these code changes.

## Research / references used

- GitHub Actions CI workflow `.github/workflows/ci.yml`.
- PR #966 and merged-main failure run `52725030274`.
- `AGENTS.md` requires hosted CI for the active Nova customer workload path and prohibits local test suites for this goal.
- Repository Actions permission state and the current GitHub Status page were checked after PR #967 remained without a run.

## Work planned for the PR

- Carry forward the exact PR #966 implementation and verification report.
- Run the required full hosted CI on an opened, ready PR.
- Record the run and any failures before merge.

## Acceptance criteria

| Criterion | Status |
|---|---|
| The final candidate receives non-skipped hosted CI checks. | Not met yet; no run/check is attached to PR #967. |
| CI passes, including Python, documentation, local-e2e, cloud contracts, policy, security and supply-chain checks. | Pending. |
| No local test suite or AWS mutation is performed. | Met. |

## Acceptance status

Blocked pending GitHub scheduling or an authorized way to start the required PR workflow; the repository's required CI gate cannot be bypassed.

## Tests / validation performed

- `git diff --check` passed on the carried-forward implementation.
- No local test suite was run.
- No hosted CI run exists for PR #967's current head yet.

## Evidence files produced

- `docs/tickets/ticket967.md`
- The implementation and evidence files are carried forward from PR #966.

## Boundaries

This PR does not create AWS resources, generate a customer plan, approve a plan, apply infrastructure or claim a workload acceptance gate.

## Follow-up work

Merge only after required hosted CI passes and the duplicate PR #966 is closed. Then run the same-commit AWS canary, followed by one protected plan and exact plan review.


## Retry evidence — GitHub App branch update

- The owner authorized clearing any available GitHub approval prompt. PR #967 currently has no pending review or Actions run; Actions is enabled at repository level.
- A connected GitHub integration is now updating this ticket on the PR branch to create a fresh hosted push/PR synchronization event. Verify the resulting run by its exact head SHA before proceeding.
- This update does not bypass CI requirements or authorize customer plan approval/application.
