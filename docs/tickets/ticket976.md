# ticket976 — expose safe hosted plan policy denial diagnostics

PR: https://github.com/Bepoadewale/davdeploy/pull/976
Branch: `fix/nova-policy-denial-diagnostics`

## Problem / goal

Make a hosted Nova plan-policy denial explainable without exposing customer
proposal contents, Terraform values, credentials, or unrestricted runner logs.
Keep denied plans fail-closed and non-approvable.

## Current repo state

- Main is `cdd47423fc8fd4af0ceb02313b9cca04e6f5c049` (PR #975).
- Current protected control-plane plan/apply and same-commit read-only canary
  passed on that commit.
- Existing hosted request `94f1f995-0250-45d7-be0b-8570e567a874` and CodeBuild
  build `davdeploy-nova-plan-only:a10b752a-809e-4744-8dac-5dc9ed5fe061` ended
  with `PLAN_POLICY_DENIED`, while the customer-facing run record reports only
  `CODEBUILD_FAILED`.
- The submitted candidate is not being retried. No customer plan was saved,
  approved, or applied, and no customer infrastructure was created.

## Research / references used

- `apps/api/src/davdeploy/nova_plan_codebuild.py` — policy verdict and runner
  failure handling.
- `apps/api/src/davdeploy/nova_plan_dispatch.py` — exact, encrypted result
  verification.
- `apps/api/src/davdeploy/service.py` — failed CodeBuild reconciliation and
  customer-facing run details.
- `apps/api/src/davdeploy/generated_plan_policy.py` — bounded policy finding
  codes and summaries.
- `docs/DEVELOPMENT_WORKFLOW.md` and `AGENTS.md` — hosted-only validation,
  one watcher, and no retry of the same candidate.

## Work planned for the PR

- Store a bounded denial result using the existing encrypted/versioned result
  path and the exact run/build binding.
- Verify the failure result with the expected bucket owner, KMS key, object
  version, canonical digest, and exact CodeBuild identity.
- Persist and expose only allowlisted policy finding codes and a fixed safe
  summary; reject malformed or unbound results.
- Add hosted-CI regression coverage for safe failure details, tampering,
  cross-run binding, and the unchanged non-approvable failure state.
- Record hosted CI and follow-up deployment evidence here. Do not retry the
  existing submitted revision.

## Acceptance criteria

| Criterion | Status |
|---|---|
| A policy-denied build reports its safe finding codes in the authenticated run detail. | Implemented; hosted CI pending |
| Failure evidence is bound to the exact run and CodeBuild build and verified with existing encryption and object-integrity checks. | Implemented; hosted CI pending |
| No proposal values, secret values, customer account IDs, or raw runner logs are returned. | Regression coverage added; hosted CI pending |
| A policy-denied run remains failed and cannot produce an approvable artifact. | Preserved in implementation; regression coverage added; hosted CI pending |
| Hosted GitHub CI passes on the final PR head. | Pending |
| The existing submitted revision is not retried. | Met; no further run will be started against it. |

## Acceptance status

Implemented with hosted CI pending. The denial result is stored under the
existing encrypted/versioned result path and validated against its run/build
identity and bounded schema before adding the safe codes to the failed run
detail. Hosted CI found stale test expectations, missing failure-code allowlist
entries, a missing type import, and a complexity-ratchet failure; these have
been corrected. CI run `52886868368` also found the PR report missing required
subsections; the report has been corrected. CI run `52887215396` then passed
policy, documentation, supply-chain, security, and cloud-contract checks, but
found the reconciliation function one complexity point over its limit. That
branch has been split into a second helper. The current PR head still needs a
full hosted CI run. The existing submitted revision remains excluded from
retries.

## Tests / validation performed

- Read-only hosted API inspection confirmed the run state is `FAILED` and its
  public code is `CODEBUILD_FAILED`.
- Read-only CodeBuild/CloudWatch inspection confirmed the runner's bounded
  failure code is `PLAN_POLICY_DENIED` and no result artifact was produced.
- `git diff --check` — passed.
- No local test suite will be run for the active Nova workload goal; validation
  will use required hosted GitHub Actions checks. The new regression cases have
  not yet passed hosted CI; earlier runs exposed the issues listed above.

## Evidence files produced

- `docs/test/test976.md` — PR verification and any hosted deployment evidence.
- Baseline request `94f1f995-0250-45d7-be0b-8570e567a874`.
- CodeBuild build `davdeploy-nova-plan-only:a10b752a-809e-4744-8dac-5dc9ed5fe061`.

## Boundaries

- Do not weaken plan-policy checks or turn a denial into a reviewable plan.
- Do not expose Terraform values, proposal text, secrets, or raw logs.
- Do not approve, apply, destroy, or retry the existing candidate.
- Keep permissions and result reads limited to the existing plan-run workflow.

## Follow-up work

After this diagnostics change is deployed, prepare a fresh, supported customer
revision and make one review-only hosted request. Review the exact policy
findings and complete plan evidence before considering any customer approval.
