# ticket977 — record the post-release hosted entitlement gate

PR: https://github.com/Bepoadewale/davdeploy/pull/977
Branch: `docs/r1-entitlement-blocker-evidence`

## Problem / goal

Record the first post-deployment customer smoke result after safe policy-denial
diagnostics shipped. Keep billing entitlement blocks distinct from runner or
Terraform failures so agents do not retry a candidate that never reached plan
generation.

## Current repo state

- PR #976 is merged at `a9896d0df0f3ad25a74d6172cb2c18c96480651c`.
- Main CI `52890815151`, hosted canary `52894830050`, Terraform plan
  `52891661191`, and Terraform apply `52892170534` succeeded.
- The post-deploy hosted plan smoke used fresh submitted revision
  `8836ca48-ba78-4f5b-809a-42cec952afb3` and returned HTTP 403 before creating a
  generated-plan run. The response was `subscription_entitlement_denied` for
  `plans_created` because the workspace trial had expired.
- Read-only subscription status confirmed plan `beta`, state `TRIAL`, with trial
  end `2026-11-15T15:30:22.928Z`.
- A separate attempt to produce a new architecture review for the full
  PostgreSQL, Valkey, Cognito, S3, SQS, Secrets Manager, and Polly composition
  returned HTTP 409 because no current deployment profile supports that full
  set. No deployment plan was created by that attempt.
- No generated Terraform plan or artifact was produced, no CodeBuild run
  started, and no customer AWS infrastructure changed.
- Fresh customer review revision `8836ca48-ba78-4f5b-809a-42cec952afb3` is
  `SUBMITTED`. A separate unsubmitted draft `1e7d8167-6be2-4a5b-adfa-3ada3817d0a0`
  remains `DRAFT` and was not used for the hosted smoke.

## Research / references used

- `docs/PAID_CUSTOMER_READINESS.md` — eight release scope and exit evidence.
- `docs/test/test976.md` — hosted denial diagnostic implementation and CI.
- `docs/DEVELOPMENT_WORKFLOW.md` — one hosted request per fresh candidate and
  no retries of unchanged candidates.
- Hosted run `52894830050` — read-only post-deploy canary.
- Hosted request revision `8836ca48-ba78-4f5b-809a-42cec952afb3` — entitlement
  denial before generated-plan-run creation.

## Work planned for the PR

- Record merge, protected apply, post-deploy canary, subscription state, and
  hosted smoke result in the readiness roadmap and evidence log.
- Mark the entitlement gate as functioning while keeping Release 1 acceptance
  blocked until a fresh hosted request can reach plan generation.
- Record the unsupported full-composition architecture result as a separate
  compatibility/design follow-up; do not claim that workload as supported.

## Acceptance criteria

| Criterion | Status |
|---|---|
| The hosted smoke is recorded as blocked by entitlement before generated-run creation. | Met |
| The expired trial state and date are recorded without exposing account identifiers. | Met |
| The Release 1 smoke is not misreported as a Terraform or Nova failure. | Met |
| The unsupported composition finding is recorded for a future supported-profile decision. | Met |
| No customer infrastructure mutation or billing bypass is performed. | Met |

## Acceptance status

Documentation complete. Hosted CI run
[52896628750](https://github.com/Bepoadewale/davdeploy/actions/runs/52896628750)
passed all required checks on the evidence commit. The owner workspace must
have an active entitlement before another hosted plan request can be made. The
submitted revision must not be retried while the entitlement remains expired.

## Tests / validation performed

- Read-only subscription status check confirmed plan `beta` and expired `TRIAL`
  state.
- The hosted smoke returned HTTP 403 before a generated-plan run was created.
- `git diff --check` — passed.
- Hosted GitHub Actions CI run [52896628750](https://github.com/Bepoadewale/davdeploy/actions/runs/52896628750) — all required checks passed.
- Local test suites are not applicable; hosted docs-conventions CI will validate
  this documentation-only PR. Initial checks while the PR was a draft were
  skipped; the ready PR checks passed.

## Evidence files produced

- `docs/test/test977.md` — post-release hosted entitlement and compatibility
  evidence.
- `docs/PAID_CUSTOMER_READINESS.md` — current gate snapshot.

## Boundaries

- Do not retry the submitted revision while the workspace entitlement is
  expired.
- Do not alter subscription state or bypass plan admission.
- Do not approve or apply a customer plan without a successful review-only plan
  artifact and explicit owner authorization.

## Follow-up work

After the workspace has an active paid plan or trial extension, create one fresh
submitted revision and run one review-only hosted smoke. Use Release 2 or Release
5 work to define a supported architecture for the full requested integration
composition before presenting that configuration as available to customers.
