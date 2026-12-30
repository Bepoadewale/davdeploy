# ticket966 — unblock the Nova container release candidate

PR: https://github.com/Bepoadewale/davdeploy/pull/966
Branch: codex/nova-container-rc-ci

## Problem / goal

Restore green merged-main CI after the runtime capability and role-template preflight changes, so the hosted Nova customer workload flow can proceed.

## Current repo state

- Main CI run `52725030274` failed after PRs #964 and #965 merged; no protected plan or customer workload request has advanced since.
- Python and local-e2e reported five test failures: one legacy ticket marker, one custom-domain test passing a worker boundary without enabling a worker, and three compiled Polly blueprint failures because deterministic compiler output was rejected as model-authored ownership tags.
- `docs-conventions` also rejected the historical ticket #964 and evidence #965 for missing current required markers.
- The latest workload project is `fitness-backend-hosted-container`; no customer AWS resources have been created.

## Research / references used

- Merged-main GitHub Actions run `52725030274` and its failed `docs-conventions`, `python`, and `local-e2e` job logs.
- `apps/api/src/davdeploy/generated_deployment_contract.py`
- `apps/api/src/davdeploy/terraform_generation.py`
- `apps/api/src/davdeploy/nova_container_blueprint.py`
- `tests/test_container_custom_domain.py`
- `AGENTS.md` Nova release-candidate workflow and docs convention checker.

## Work planned for the PR

- Permit only the exact Polly runtime capability tag on a typed IAM role when a trusted deterministic proposal is validated; keep arbitrary reserved tags forbidden.
- Mark Nova model response validation as untrusted so the model cannot author that exception.
- Correct the custom-domain fixture to enable the worker it claims to test.
- Bring ticket #964 and ticket/evidence #965 into the enforced repository documentation format.
- Record CI outcomes and remaining hosted gates in this ticket and `docs/test/test966.md`.

## Acceptance criteria

| Criterion | Status |
|---|---|
| Deterministic Polly blueprint proposals survive validation and serialize/reload. | Pending hosted CI. |
| Untrusted model output cannot set DavDeploy ownership or runtime capability tags. | Pending hosted CI. |
| Custom-domain incompatibility coverage exercises an enabled worker. | Pending hosted CI. |
| Required docs conventions pass for all existing and new ticket/evidence files. | Pending hosted CI. |
| Full required merged PR CI passes. | Pending hosted CI. |
| No AWS mutation occurs in this PR. | Met; this PR is code, tests, and evidence only. |

## Acceptance status

In progress. The changes are being validated by hosted PR CI; no local test suite is run for the active Nova goal.

## Tests / validation performed

- `git diff --check` will be recorded after implementation.
- No local test suite is run, per the active Nova customer-workload workflow.
- Required hosted PR checks are pending.

## Evidence files produced

- `docs/tickets/ticket966.md`
- `docs/test/test966.md`

## Boundaries

This PR creates no AWS resources and does not run a customer plan, approval, apply, or teardown. A green CI run only clears repository checks; the next gates remain a same-commit read-only canary, protected plan, plan review, and customer workload acceptance.

## Follow-up work

After CI passes, run one read-only canary on the exact main commit. If it passes, run the protected plan once and inspect its exact saved plan before requesting or performing any apply. Preserve all approval, cost, policy, tenant isolation, and teardown checks.
