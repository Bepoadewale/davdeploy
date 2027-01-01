# ticket1013: keep the API Lambda environment under 4 KB

PR: #1013
Branch: lambda-env-under-4kb

## Problem / goal
After #1010, the control-plane Terraform plan failed on `aws_lambda_function` (run 53118430890). Adding the GitHub App client ID, OAuth secret ARN and callback URL brought the API Lambda's environment to 4218 bytes, over Lambda's 4096-byte limit.

## Current repo state
- The live environment has 57 variables and 3944 bytes.

## Research / references used
- AWS Lambda quotas: the total size of environment variables is at most 4 KB.

## Work planned for the PR
- The public client ID is read from the OAuth secret JSON (`client_id`), which now holds it.
- The callback URL is derived from `DAVDEPLOY_FRONTEND_ORIGIN`.
- The unused `DAVDEPLOY_GITHUB_APP_INSTALLATION_ID` is dropped from the Lambda environment.
- The `github_app_client_id` variable and its workflow input are removed.

## Acceptance criteria
- The environment computed from live values is at most 4096 bytes. The plan succeeds.

## Acceptance status
Computed: 4022 bytes (3932 after #1012). The plan result is recorded in docs/test/test1013.md.

## Tests / validation performed
- Two new tests in tests/test_integration_contracts.py. Full suite: 3818 passed. `make lint` passed.

## Evidence files produced
- docs/test/test1013.md.

## Boundaries
- No behaviour change beyond where the values come from.

## Follow-up work
- Move more static values out of the environment if new ones are needed.
