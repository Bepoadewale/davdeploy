# ticket981 — refresh eight-release evidence status

PR: https://github.com/Bepoadewale/davdeploy/pull/981
Branch: `docs/refresh-eight-release-status`

## Problem / goal

The central paid-readiness snapshot did not reflect merged Releases 2–8 and
still said no profile supported the requested composition after #980 added the
bounded Polly capability. Reconcile implementation status with current PR and
hosted evidence without treating merged code or CI as customer certification.

## Current repo state

- Backend implementation PRs #956–#961 are merged; follow-up workload and
  hosted-gate fixes through #982 are merged.
- Frontend implementation PRs #136–#144 are merged, including Release 2 and
  Releases 4–8.
- The hosted fitness-backend request remains blocked by the expired owner
  workspace trial. No customer workload has been deployed.
- Release 4's Aurora restore drill passed, but its tagged restore target is
  retained pending explicit cleanup approval.

## Research / references used

- GitHub merge state for backend PRs #956–#961 and #976–#982.
- GitHub merge state for frontend PRs #136, #137, and #139–#144.
- `docs/test/test977.md` — expired entitlement and hosted smoke result.
- `docs/test/test978.md` and `docs/status/paid-readiness-release-4.md` — restore
  result and remaining live evidence.
- `docs/tickets/ticket958.md` and frontend `docs/tickets/ticket139.md` — Release
  4 implementation boundaries.
- `docs/tickets/ticket959.md`, `ticket960.md`, and `ticket961.md` — Release 6,
  7 and 8 implementation/evidence boundaries.
- Backend #980 and #982 — bounded verified Polly speech capability and its
  full-suite regression fix.

## Work planned for the PR

- State that implementation/documentation PRs for Releases 1–8 have merged,
  while making clear that customer acceptance remains incomplete.
- Record each release's implemented work and its remaining live acceptance
  evidence.
- Correct the stale claim that no profile supports Polly and retain the
  unverified status for the complete pinned customer workload.
- Include #982's CI-verified normalization fix in the merged implementation
  record.
- Record the expired entitlement, lack of customer workload, and retained
  restore target accurately.

## Acceptance criteria

| Criterion | Status |
|---|---|
| Release implementation and documentation merge state reflects GitHub. | Met; run 52918883695 |
| Remaining acceptance evidence is stated separately from code/CI completion. | Met; run 52918883695 |
| The pre-#980 unsupported-profile result is not presented as current behavior. | Met; run 52918883695 |
| The expired-trial gate and retained restore resources are stated accurately. | Met; run 52918883695 |
| Required GitHub Actions checks pass. | Met; all eight checks passed in run 52918883695 |

## Acceptance status

The status snapshot and evidence record are updated. All eight required checks
passed in run [52918883695](https://github.com/Bepoadewale/davdeploy/actions/runs/52918883695).
This PR makes no product, entitlement, hosted-customer or AWS resource change.

## Tests / validation performed

- Read-only GitHub PR metadata confirmed the listed backend and frontend PRs are
  merged.
- Cross-checked the hosted denial and restore measurements against
  `test977.md`, `test978.md` and the Release 4 status record.
- `git diff --check` — passed.
- GitHub Actions run [52918883695](https://github.com/Bepoadewale/davdeploy/actions/runs/52918883695)
  — all eight checks passed on the readiness snapshot candidate after #982
  merged.
- No local test suite, hosted customer request or AWS mutation was run.

## Evidence files produced

- `docs/PAID_CUSTOMER_READINESS.md`
- `docs/test/test981.md`

## Boundaries

- Do not change subscription entitlement or retry hosted planning while the
  trial is expired.
- Do not claim a complete fitness-backend plan/build or any customer workload
  deployment from the Polly capability and CI checks alone.
- Keep the restore cluster and instance until explicit cleanup approval is
  provided.

## Follow-up work

- When subscription entitlement is active, make one fresh review-only hosted
  request for the pinned fitness-backend revision and continue the workload
  lifecycle only through its existing exact-plan approval gates.
- Complete the live Release 3, 4, 5, 6, and 8 acceptance evidence with the
  appropriate authorized workspace/customer.
