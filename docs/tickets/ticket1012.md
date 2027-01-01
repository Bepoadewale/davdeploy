# ticket1012: let every workspace package

PR: #1012
Branch: packaging-for-every-workspace

## Problem / goal
Packaging, the first deploy step (DeploymentActions.tsx:170), only worked for the owner's workspace, the only ID on `DAVDEPLOY_SERVERLESS_CERTIFICATION_WORKSPACE_IDS`. A new customer could sign up, connect AWS and get a plan approved, and then be refused. The allowlist was the only guard against reading another workspace's private source, so it could go only after davdeploy #1010 bound GitHub installations to workspaces.

## Current repo state
- `_create_serverless_certification_run` raised "workspace is not allowlisted for hosted renderer certification" for every other workspace.

## Research / references used
- `queue_cloud_execution_run` already claims an `execution_jobs` entitlement (the trial allows 10) before a run is queued.
- Since #1010, source tokens are minted only for repositories the run's own workspace connected.

## Work planned for the PR
- Remove the workspace allowlist check, the `serverless_certification_workspace_ids` variable, its Lambda environment value and its workflow input.
- Keep the administrator requirement and the `SERVERLESS_API_HOSTED_CERTIFICATION_ENABLED` switch.

## Acceptance criteria
- A workspace on no list can create a packaging run. Starting it claims its entitlement and is refused once the trial has expired.
- The environment switch still refuses all runs when off.

## Acceptance status
Met in tests. Live evidence from a second workspace is in docs/test/test1012.md.

## Tests / validation performed
- tests/test_cloud_execution.py: the allowlist test was replaced by two cases. Full suite: 3809 passed. `make lint` passed.

## Evidence files produced
- docs/test/test1012.md.

It also brings the runtime environment back under the repository's 4000-byte precondition: it was 4032 bytes with #1010, and the control-plane plan failed on `aws_lambda_function` until this removal.

## Boundaries
- Builds still run in the operator's CodeBuild project. Abuse is limited by the sign-up Turnstile check (#1011), the trial's job limit and CodeBuild concurrency.

## Follow-up work
- Remove the now-unused `SERVERLESS_CERTIFICATION_WORKSPACE_IDS_JSON` repository variable.
