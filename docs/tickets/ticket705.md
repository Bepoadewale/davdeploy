# ticket705

PR: #705
Branch: `fix/terraform-apply-event-source-mapping-permission`

## Problem / goal

Allow the protected Terraform apply role to update the DavDeploy worker Lambda event source mapping using least-privilege permissions.

## Current repo state

The apply role grants Create, Update, and Delete event source mapping actions against Lambda function ARNs. The apply workflow reached the event source mapping update after successfully updating the Lambda functions, but AWS rejected `lambda:UpdateEventSourceMapping` because the policy resource did not match the event source mapping API authorization model.

## Research / references used

- Apply run `50618774049`: AccessDenied for `lambda:UpdateEventSourceMapping` on the DavDeploy worker event source mapping.
- [AWS Lambda permissions for event source mappings](https://docs.aws.amazon.com/lambda/latest/dg/permissions-user-function.html): event source mapping actions use `Resource: "*"` and can be restricted by the `lambda:FunctionArn` condition key.
- `infrastructure/terraform/terraform-operations-bootstrap/main.tf`, which defines the GitHub Terraform apply role policy.

## Work planned for the PR

- Move event source mapping actions out of the function-ARN permission statement.
- Grant Create, Update, and Delete only with a condition matching the exact `davdeploy-worker` function ARN.
- Add a regression check preventing the mapping permissions from becoming unconditioned or broadening to other functions.
- After merge, apply the permission update through the existing remote Terraform state and run the protected serverless plan/apply again.

## Acceptance criteria

- [x] Event source mapping actions use `Resource = "*"` with an exact `lambda:FunctionArn` condition for `davdeploy-worker`.
- [x] Function operations remain scoped to DavDeploy Lambda function ARNs.
- [x] Required GitHub Actions checks pass.
- [x] Remote operations-bootstrap plan is reviewed and its apply succeeds through the PID-based monitor.
- [x] A fresh protected serverless apply completes and runs its database migration verification.

## Acceptance status

Implementation, required GitHub Actions checks, and deployment pass. PR #705 was merged as `8eff8e9`. The operations-bootstrap monitor run `event-source-705-operations-bootstrap` applied the scoped worker mapping policy. Protected plan `50622388354` and apply `50622887362` completed; the worker event mapping is Enabled and the apply verified database migrations. The first CI event used the initial draft PR description and failed the required verification-report check; the corrected synchronized run passed.

## Tests / validation performed

- No local test suite run. Regression assertions and policy validation passed in GitHub CI.
- AWS documentation research confirms the required resource and condition pattern.
- Initial CI run `50619580718`: policy and Python checks passed; the report check read the initial draft description before it was updated.
- Synchronized CI run `50620237424` — all eight required checks passed, including Python regression tests, Terraform security, cloud contracts, and local E2E.
- `terraform -chdir=infrastructure/terraform/terraform-operations-bootstrap state list` with the configured AWS profile confirmed this root uses the existing remote state.
- `terraform -chdir=infrastructure/terraform/terraform-operations-bootstrap plan -input=false -no-color` — reviewed plan had 2 additions, 1 update, and no destroy; the scoped policy change allowed only the worker event mapping.
- PID monitor run `event-source-705-operations-bootstrap` — succeeded; log: `/var/folders/p1/wtz8hss162jgrh2bgrn3fwn40000gn/T/davdeploy-terraform-runs/event-source-705-operations-bootstrap.log`.
- Protected plan `50622388354` — 0 additions, 9 updates, 0 destructions.
- Protected apply `50622887362` — 0 additions, 9 updates, 0 destructions; database migrations completed successfully.
- Read-only AWS check confirmed the worker event source mapping is Enabled and the Aurora cluster is available with `idle_session_timeout=900000` (dynamic, user-set).

## Evidence files produced

- Run `50618774049` contains the partial apply results and the exact AccessDenied response.
- No customer workload was run by this PR.

## Boundaries

This change only grants Terraform permission to manage event source mappings associated with the `davdeploy-worker` function. It does not permit mapping management for other functions.

## Follow-up work

Permission and deployment blockers are resolved. Resume the separate customer workload acceptance gates.
