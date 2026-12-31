# ticket979 — reconcile Lambda capacity evidence

PR: https://github.com/Bepoadewale/davdeploy/pull/979
Branch: `docs/resolve-lambda-cap-status`

## Problem / goal

The status note for the 4 KiB Lambda environment failure still described the issue and its post-fix protected plan as pending. PR #972 moved the export settings into the SSM runtime config, and a later protected release containing that fix passed plan, exact apply, and post-deploy canary. Align the readiness roadmap and the earlier evidence records with that verified outcome.

## Current repo state

- PR #972 is merged and present in deployed descendant commit `a9896d0df0f3ad25a74d6172cb2c18c96480651c`.
- Protected plan `52891661191`, exact saved-plan apply `52892170534`, and post-deploy canary `52894830050` passed for that commit.
- A later customer plan smoke was denied before plan generation by the expired trial entitlement. This PR does not change that gate or claim a customer workload deployment.

## Research / references used

- `docs/tickets/ticket972.md` and `docs/test/test972.md` — original capacity fix and measurements.
- `docs/test/test977.md` — deployed release and subsequent entitlement denial.
- `docs/PAID_CUSTOMER_READINESS.md` — current release gate snapshot.
- GitHub PRs #972 and #976 and their protected deployment runs.

## Work planned for the PR

- Mark the 4 KiB environment issue resolved and deployed in the focused status note.
- Record the later protected plan, exact apply, and canary in the original #972 evidence.
- Update the eight-release hosted-gate snapshot to separate the resolved Lambda issue from the expired-trial customer smoke blocker.

## Acceptance criteria

| Criterion | Status |
|---|---|
| The capacity status note matches the deployed Terraform configuration and evidence. | Met in this PR |
| The #972 ticket and test record the successful descendant plan, apply, and canary. | Met in this PR |
| The roadmap retains the expired-trial denial and does not claim customer plan generation. | Met in this PR |
| No AWS/customer resource or entitlement is modified. | Met; documentation-only |
| Required GitHub Actions checks pass. | Pending |

## Acceptance status

The documentation changes are complete. Required PR checks are pending. The Release 1 customer smoke remains blocked by the expired entitlement; no entitlement or customer workload state is changed here.

## Tests / validation performed

- Source records cross-checked against GitHub run metadata and merge ancestry: PR #972 is an ancestor of deployment commit `a9896d0d`; plan, apply, and canary runs all concluded successfully.
- `git diff --check` — pending on final candidate.
- No local test suite or AWS call was needed for this documentation-only correction.

## Evidence files produced

- `docs/status/paid-readiness-lambda-env-cap.md`
- `docs/test/test972.md`
- `docs/tickets/ticket972.md`
- `docs/PAID_CUSTOMER_READINESS.md`
- `docs/test/test979.md`

## Boundaries

- Do not alter subscription entitlement, retry the blocked hosted smoke, approve a customer plan, or apply customer infrastructure.
- Preserve the Lambda 4 KiB guard and keep secrets out of plaintext SSM runtime config.

## Follow-up work

- After active entitlement exists, perform one fresh review-only customer smoke as recorded in `test977`.
