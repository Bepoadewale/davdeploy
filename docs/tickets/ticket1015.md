# ticket1015: grant the GitHub OAuth secret by resource policy

PR: #1015
Branch: oauth-secret-resource-policy

## Problem / goal
Apply run 53125616220 failed on `aws_iam_role_policy.api` with "LimitExceeded: Maximum policy size". By then the API and worker Lambdas had already been updated to set `DAVDEPLOY_GITHUB_APP_OAUTH_SECRET_ARN`, which their role could not read. Service-backed API requests returned 500 from about 10:29 to 10:40 UTC, until the variable was removed from both Lambdas by hand.

## Current repo state
- davdeploy-api's six inline policies total 10,133 of IAM's 10,240-character aggregate limit. #1010 added one more statement for the OAuth secret.

## Research / references used
- IAM quotas: the aggregate inline policy size for a role is 10,240 characters.
- In one account, an allow in a Secrets Manager resource policy is enough for GetSecretValue; the secret uses the AWS-managed key.

## Work planned for the PR
- Remove the inline statement. The secret `davdeploy/github-app-oauth`, which is created outside Terraform, carries a resource policy allowing `arn:aws:iam::654654474502:role/davdeploy-api` GetSecretValue (applied, public policies blocked).
- A regression test that keeps the inline grant out.

## Acceptance criteria
- The control-plane apply succeeds, and the API reads the OAuth secret.

## Acceptance status
The resource policy is live and verified. The apply result is recorded in docs/test/test1015.md.

## Tests / validation performed
- `iam simulate-principal-policy` with the resource policy: allowed.
- With the variable restored on davdeploy-api, `/api/v1/blog/posts` returned 200.
- Full suite: 3829 passed. `make lint`: passed.

## Evidence files produced
- docs/test/test1015.md.

## Boundaries
- No change to other grants.

## Follow-up work
- Move more inline grants to bootstrap-owned managed policies before adding new ones.
