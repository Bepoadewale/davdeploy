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
- [ ] Remote operations-bootstrap plan and apply succeed through the PID-based monitor.
- [ ] A fresh protected serverless apply completes and runs its database migration verification.

## Acceptance status

Implementation and required GitHub Actions checks pass. The immediately preceding protected apply already updated the API, migration, worker, policy, Cognito functions, Nova plan-only CodeBuild environment, and IAM policy; it failed only when updating the worker event source mapping. The first CI event used the initial draft PR description and failed the required verification-report check; the corrected synchronized run passed.

## Tests / validation performed

- No local test suite run. Regression assertions and policy validation passed in GitHub CI.
- AWS documentation research confirms the required resource and condition pattern.
- Initial CI run `50619580718`: policy and Python checks passed; the report check read the initial draft description before it was updated.
- Synchronized CI run `50620237424` — all eight required checks passed, including Python regression tests, Terraform security, cloud contracts, and local E2E.

## Evidence files produced

- Run `50618774049` contains the partial apply results and the exact AccessDenied response.
- No customer workload was run by this PR.

## Boundaries

This change only grants Terraform permission to manage event source mappings associated with the `davdeploy-worker` function. It does not permit mapping management for other functions.

## Follow-up work

Apply this policy through the operations-bootstrap remote state, then rerun the saved-plan workflow from the new main commit and verify the migration result.
