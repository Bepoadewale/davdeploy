# ticket963 — Release 2: source compatibility before packaging

PR: #963
Branch: `codex/paid-readiness-release2-compatibility`

## Problem / goal

Complete the Release 2 compatibility gate (B7) for source-artifact builds. A legacy submitted
Lambda revision for `fitness-backend` reached CodeBuild even though the repository has no supported
root Lambda entrypoint. Reject a layout that cannot serve the selected workload before starting
the paid package build, and make the failure actionable.

## Current repo state

- Main is at merge commit `d4e3d5faf0c1230cc88a6ecf40f21c4095d8de24`; Release 1 PR #962 is merged.
- The protected control-plane apply and `/healthz` check passed. Hosted canary, plan and apply are
  recorded in [`test962.md`](../test/test962.md).
- Submitted revision `295f6ca4-55c3-45f2-9f47-f37f2af5ba69` selected `aws-lambda-api` for
  `fitness-backend`. Its stored repository analysis has `requirements.txt` but no root `index.py`.
- Source build `b377ffa0-c578-4c37-83f7-627e1ec5dedd` failed before Nova because the pinned
  repository did not have a regular root `index.py` entrypoint. It created no customer
  infrastructure.

## Research / references used

- Local `apps/api/src/davdeploy/repository_compatibility.py` defines supported root layouts.
- Local `ProductService._require_supported_repository` gates new repository-driven planning, but
  previously submitted revisions can reach the certification build path without a selected-layout
  check.
- Hosted CLI evidence for the revision and build run is recorded in `docs/test/test963.md`.
- Release dependencies are listed in `docs/PAID_CUSTOMER_READINESS.md`.

## Work planned for the PR

- Check the immutable revision's repository compatibility evidence against the selected workload
  type before recording or queuing `build-artifact`.
- Fail closed when the analysis is missing, unsupported, or does not include the selected builder's
  required root layout.
- Add a regression case for the observed Flask `app.py` / Lambda `index.py` mismatch.
- Record the actual hosted failure and the CI result in this ticket and its evidence file.

## Acceptance criteria

| Criterion | Status |
|---|---|
| Unsupported or mismatched layouts are rejected before a cloud execution run is created. | Regression test and required CI passed; hosted verification pending. |
| A supported layout matching the selected workload remains eligible for isolated packaging. | Existing supported-layout coverage and required CI passed. |
| The error tells the customer what root layout the selected workload needs. | Error assertion and required CI passed. |
| The hosted failure is recorded with its exact repo, commit, region, run and no-customer-infrastructure boundary. | Recorded in `docs/test/test963.md`. |

## Acceptance status

Partially met: the hosted evidence is captured, and the compatibility guard plus regression
coverage passed required CI. The post-change hosted behavior remains unverified because this
project has no compatible submitted repository.

## Tests / validation performed

- Read-only hosted CLI inspection confirmed the submitted revision is `SUBMITTED`, selected
  `aws-lambda-api`, and has no root Lambda entrypoint in its stored manifest evidence.
- Hosted CodeBuild source-artifact run failed with the expected missing-entrypoint error; no
  customer infrastructure was created.
- No local test suite was run. The first GitHub run was for the draft and skipped the full matrix;
  `nova-contracts` passed. Required CI passed in run
  [52703363633](https://github.com/Bepoadewale/davdeploy/actions/runs/52703363633).

## Evidence files produced

- `docs/tickets/ticket963.md`
- `docs/test/test963.md`

## Boundaries

- The compatibility guard must run before `CodeBuild` is started.
- No plan is generated, approved, applied or destroyed by this PR.
- Customer infrastructure permissions, approval requirements and workload execution remain
  unchanged.

## Follow-up work

- Run one hosted plan-only request only after a customer repository and workload type pass the
  compatibility gate. Do not retry the failed revision or start another build against the same
  incompatible layout.
- Continue Release 2 private-repository packaging and compatibility acceptance in the same
  coordinated release candidate where its code changes are ready.
