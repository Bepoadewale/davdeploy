# ticket962 — Release 1: hosted reliability and release verification

PR: #962
Branch: `codex/paid-readiness-release-1`

## Problem / goal

Complete Release 1 tasks B1, B3, B5, BD1 and BD11 from
[`docs/PAID_CUSTOMER_READINESS.md`](../PAID_CUSTOMER_READINESS.md), coordinating with frontend
F9 already delivered in PR [#136](https://github.com/Bepoadewale/davdeploy-frontend/pull/136).
Establish the current hosted release, verify a review-only Nova plan request, and reconcile
customer-facing claims with the evidence.

The first hosted plan smoke exposed a prerequisite cycle: Nova needs a pinned source artifact to
generate a plan from a submitted revision, but the artifact-build endpoint previously required
that revision to be approved. Allow the isolated, infrastructure-free artifact build for the
submitted immutable revision so the owner can review the generated plan before approving it.

## Current repo state

- Main commit `22ff2a4d2de0b9372b29259e43d205d5b82ffae9` passed the read-only hosted environment
  canary in run [52683966451](https://github.com/Bepoadewale/davdeploy/actions/runs/52683966451).
- The Terraform plan workflow succeeded on that exact commit in run
  [52685088092](https://github.com/Bepoadewale/davdeploy/actions/runs/52685088092).
- The plan is complete and applyable: 10 resource changes, zero creates, zero destroys, and two
  IAM-role inline-policy drift records. The updated policy targets are exact versioned release
  objects; no IAM action was added or removed.
- The published discovery-role template object matches the checked-in SHA-256. The
  `terraform-plan` environment URL points to that immutable object.
- Protected Terraform apply run [52685946900](https://github.com/Bepoadewale/davdeploy/actions/runs/52685946900)
  completed successfully on the planned commit; the workflow verified database migrations and the
  hosted `/healthz` endpoint returned `status=ok`.

## Research / references used

- Local service implementation: `_create_serverless_certification_run`,
  `_verified_nova_source_artifact`, and `_source_artifact_build` in
  `apps/api/src/davdeploy/service.py`.
- Hosted evidence: GitHub Actions runs linked above and failed hosted smoke request recorded in
  `docs/test/test962.md`.
- Product acceptance sequence: `docs/PAID_CUSTOMER_READINESS.md`.

## Work planned for the PR

- Permit a source-only artifact build for a submitted immutable revision.
- Keep all customer infrastructure lifecycle phases approval-gated.
- Record exact hosted evidence and remaining Release 1 gates.

## Acceptance criteria

| Task | Acceptance criterion | Status |
|---|---|---|
| B1 | The current hosted release is active and a representative hosted plan request reaches a safe review-only result. | Control plane applied and health-checked; artifact prerequisite fix passes CI in this PR; deployment and hosted plan smoke remain pending. |
| B3 | A post-release read-only canary and idempotent hosted plan smoke verify the released service without approval or apply. | Canary passed; hosted plan smoke pending deployment of the artifact prerequisite fix. |
| B5 | Plan-scoped permission gaps identify the missing action, affected resource and supported role-update path. | Backend preflight and frontend F9 are implemented; live role-repair evidence pending. |
| F9 | The browser displays every plan-scoped permission gap and a safe repair path before approval. | Delivered in frontend PR #136; hosted role-repair evidence pending. |
| BD1 | Keep the eight-release roadmap and dependencies current. | This release status is being recorded here and in the evidence log. |
| BD11 | README, beta, implementation-status and readiness claims match current hosted evidence. | Documentation reconciliation pending final hosted evidence. |

## Evidence and boundaries

- No customer plan has been approved or applied in this release.
- The read-only canary passed. The protected plan prepared the exact current-main plan and its
  immutable Lambda release artifacts; it did not apply the Terraform plan.
- The hosted plan smoke will use an already submitted, unapproved revision, one stable
  idempotency key and the production API origin. It must end in `PLAN_READY_REVIEW_ONLY` and will
  not approve, apply or destroy customer infrastructure.
- Hosted planning may incur model and build charges. Record the run ID, result and any provider
  failure before considering a retry.
- Failed smoke request `f0dcc146-a9c3-4ef0-88e6-fd38ec7eec54` was rejected during preparation
  because no successful artifact build was pinned to its submitted revision. It created no
  customer infrastructure. Do not retry that same immutable revision.
- The local follow-up allows `build-artifact` for submitted revisions while keeping plan, apply,
  health and destroy phases behind approval. The isolated package build has no customer
  infrastructure effect. CI and hosted release verification are still required.

## Follow-up work

- Merge and release the artifact-build gate change. Then select a fresh submitted revision, build
  its pinned source artifact, and run one review-only hosted plan smoke.
- Verify the plan-scoped role-repair path, reconcile customer-facing documentation, and rerun the
  required hosted CI on the completed release candidate.

## Acceptance status

- B1: Partially met; current control plane is healthy and this fix passes CI, but hosted Nova plan
  generation remains blocked until it ships.
- B3: Partially met; post-release canary passed, hosted plan smoke is pending deployment of the fix.
- B5/F9: Implementation is merged; live role-repair evidence is pending.
- BD1: Met for the current eight-release status.
- BD11: Not met; reconcile customer-facing claims after hosted evidence is complete.

## Tests / validation performed

- `git diff --check` passed before push. All required CI checks passed in run
  [52697040580](https://github.com/Bepoadewale/davdeploy/actions/runs/52697040580).
- Hosted canary, protected plan and apply passed as linked above.
- No local test suite was run. Hosted verification remains required.

## Evidence files produced

- `docs/tickets/ticket962.md`
- `docs/test/test962.md`

## Boundaries

- Packaging the pinned source repository creates no customer infrastructure.
- Approval remains mandatory before planning or mutating customer infrastructure through the
  lifecycle endpoints.
