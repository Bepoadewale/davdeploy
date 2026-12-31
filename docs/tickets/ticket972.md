# ticket972 — move export settings out of the Lambda environment

PR: https://github.com/Bepoadewale/davdeploy/pull/972
Branch: `codex/paid-readiness-runtime-config`

## Problem / goal

The protected control-plane plan for merged Release 1 code failed while evaluating an `aws_lambda_function`. The safe Terraform diagnostic identified the resource type but suppressed the underlying message. Read-only size measurements identified a likely direct cause: Release 4 added two customer-export settings to the API/worker Lambda environment, pushing the desired JSON environment beyond its Terraform precondition and AWS's 4 KiB limit. Store those non-secret values in the existing SSM runtime configuration, loaded before application modules read settings.

## Current repo state

- Main is `218e594127eeec45c5df5101e7fd186194f05443` (Release 1 PR #971).
- Protected plan run `52846585908` passed its same-commit canary requirement, uploaded immutable release packages, then failed before publishing a saved Terraform plan. Its safe diagnostic was `terraform_plan_unknown_failure` with resource type `aws_lambda_function`.
- The live API Lambda environment measured 3,944 compact JSON bytes and lacked both customer-export settings. Adding the two settings from current Terraform configuration is estimated at 4,107 Terraform-encoded bytes, over the 4,000-byte safety precondition.
- The live SSM runtime config measured 1,337 bytes. Adding the two non-secret settings is estimated at 1,490 bytes, below the 4,096-byte Standard parameter limit.
- The runtime config loader runs before the API and worker import application modules. No customer plan was approved or applied.

## Research / references used

- Protected Terraform plan `52846585908` and its safe job log.
- Read-only Lambda configuration, GitHub Actions variables, CloudTrail and IAM simulation checks.
- `infrastructure/terraform/serverless-control-plane/main.tf`: `runtime_environment`, `runtime_config`, and Lambda size preconditions.
- `infrastructure/terraform/serverless-control-plane/customer_data_exports.tf`: export bucket name and owner source.
- `apps/api/src/davdeploy/runtime_config.py`: fail-closed SSM settings loader.
- `apps/api/src/davdeploy/lambda_api.py` and `lambda_worker.py`: runtime config loads before application imports.

## Work planned for the PR

- Remove `DAVDEPLOY_CUSTOMER_DATA_EXPORT_BUCKET` and `DAVDEPLOY_CUSTOMER_DATA_EXPORT_BUCKET_OWNER` from the API/worker Lambda environment map.
- Add both values to the existing non-secret SSM runtime config document.
- Preserve environment-variable precedence and runtime behavior.
- Add CI regression coverage that verifies the export settings are sourced from runtime config and not counted in the Lambda environment.
- Run hosted CI; after merge, run the same-commit read-only canary and one protected Terraform plan, then inspect its complete safe plan summary before any apply.

## Acceptance criteria

| Criterion | Status |
|---|---|
| Export bucket settings are loaded from SSM runtime config before API/worker code reads them. | Implemented; hosted CI run `52850735167` passed |
| The Lambda environment no longer includes the two export settings and remains below 4,000 bytes. | Implemented; hosted CI run `52850735167` passed |
| The runtime config remains below the SSM Standard 4,096-byte limit. | Implemented; measured size with new settings is 1,490 bytes; hosted CI run `52850735167` passed |
| Regression coverage verifies the setting placement. | Implemented; hosted CI run `52850735167` passed |
| Hosted CI passes on the final PR head. | Passed: run `52854044535`, head `8e6cc73d341ed7ec9966ca1ccf53afd2006799de` |
| A same-commit canary and protected plan produce an inspectable result. | Met on descendant deployment commit `a9896d0d`; canary passed, plan had 10 updates and 0 adds/destroys. |
| The exact saved plan applies and the deployed runtime passes its read-only canary. | Met on `a9896d0d`; apply and post-deploy canary passed. |
| No customer plan is approved or applied by this change. | In scope; verify during execution |

## Acceptance status

The capacity finding was supported by live configuration and Terraform source. PR #972 moved both non-secret settings into the existing runtime config; hosted CI passed on the final PR head. Descendant deployment commit `a9896d0df0f3ad25a74d6172cb2c18c96480651c` then passed the protected plan (`52891661191`), exact saved-plan apply (`52892170534`), and post-deploy canary (`52894830050`). The Lambda environment-cap issue is resolved and deployed. The subsequent customer smoke was blocked separately by the expired trial; see [test977](../test/test977.md). No customer workload was approved or applied. No local test suite was run.

## Tests / validation performed

- Read-only live API Lambda environment measurement: 3,944 compact JSON bytes; both export settings absent.
- Read-only live SSM runtime config measurement: 1,337 bytes.
- Estimated `jsonencode` size with the export settings in the Lambda environment: 4,107 bytes; configured limit: 4,000.
- Estimated `jsonencode` size with the settings in runtime config: 1,490 bytes; SSM Standard limit: 4,096.
- `git diff --check` — passed.
- Hosted CI run `52849570219` — 3,698 passed, 1 failed; the static assertion included the runtime config map when checking that keys were absent from the Lambda environment. The test boundary is corrected.
- Hosted CI run `52850735167` passed all eight jobs on code head `eef0e35d`.
- Final-head hosted CI runs `52851859958` and `52852965374` passed all eight jobs on `2bf1cc21`; run `52854044535` passed all eight jobs on final head `8e6cc73d341ed7ec9966ca1ccf53afd2006799de`.
- No local test suite run.

## Evidence files produced

- `docs/tickets/ticket972.md`
- `docs/test/test972.md`
- `docs/status/paid-readiness-lambda-env-cap.md`

## Boundaries

- These are non-secret settings; do not move credentials or secret values into plaintext SSM configuration.
- Do not raise or remove the Lambda environment-size precondition.
- Do not approve or apply a customer plan.
- Do not delete versioned release artifacts from the failed protected plan.

## Follow-up work

Do not repeat the protected plan for this resolved capacity issue. After the owner workspace has an active entitlement, follow [test977](../test/test977.md) for one fresh review-only hosted customer smoke.
