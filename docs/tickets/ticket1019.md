# ticket1019: deep health check and post-deploy rollback

PR: #1019
Branch: deep-health-check

## Problem / goal
During the 1 January 2027 outage (#1015), `/healthz` kept returning 200 while every authenticated request failed, because the API could no longer read a secret. The Route 53 uptime check on `/healthz` would have stayed green. The goals:
- point the uptime check at an endpoint that uses the database and the secrets;
- check that endpoint after every deploy, and roll back if it fails.

## Current repo state
- `/healthz` returns a constant.
- `scripts/ops/ensure_uptime_checks.py` points the `davdeploy-api` Route 53 check at it.
- The apply workflow runs `terraform apply`, then migrations, with no health gate.

## Research / references used
- The Route 53 HTTPS_STR_MATCH check: 3 regions, every 30 seconds.
- The Lambda `function_updated_v2` waiter; UpdateFunctionCode from an S3 object version.
- Aurora Serverless v2 auto-pause. The cluster was awake in 109 of the last 168 hours, so a 30-second check keeps it awake for roughly 59 more hours a week, about US$15 a month at 0.5 ACU.

## Work planned for the PR
- `GET /healthz/deep`:
  - runs a real query on `organizations` through the normal session;
  - calls GetSecretValue or GetParameter with decryption on every configured secret: the GitHub App credential and OAuth secrets, the local signing key, the edge origin token and the Resend key;
  - uses the API's own role;
  - returns 200 or 503 with the check names only, never values or errors;
  - caches a pass for 60 s per instance and never caches a failure;
  - is exempt from the rate limiter. It still goes through the Aurora readiness guard and the edge-origin guard.
- The uptime check now requests `/healthz/deep`.
- `scripts/ops/post_deploy_gate.py`, run by the apply workflow:
  - **snapshot**, before apply: reads the state from a pipe and records the API and worker Lambdas' S3 code source and environment, plus the runtime config parameter, into a 0600 file in RUNNER_TEMP;
  - **check**, after apply: polls `/healthz/deep` for up to 5 minutes. It runs even when the apply failed halfway;
  - **rollback**, on failure: restores the parameter, then each function's code and environment, waiting for each update and confirming the code digest. It then checks again and fails the job either way.

  It uses the preinstalled AWS CLI, passing arguments through a private file.

## Acceptance criteria
- `/healthz/deep` returns 200 live with every check "ok".
- A denied secret or a failing query returns 503 naming the check.
- The uptime check uses the new path and is healthy.
- The apply workflow snapshots before apply and gates after it.
- A rollback restores the previous code and environment.

## Acceptance status
Met. Evidence is in docs/test/test1019.md.

## Tests / validation performed
- tests/test_deep_health.py, covering:
  - a denied secret;
  - a database failure;
  - caching;
  - the 503 body;
  - gate retries and the deadline;
  - snapshot and rollback;
  - the workflow wiring.
- The full suite.
- IAM simulation of davdeploy-api against each checked secret.

## Evidence files produced
- docs/test/test1019.md.

## Boundaries
- The rollback restores the Lambdas and the runtime config. It does not revert IAM or other infrastructure Terraform changed; the job fails, so the drift is visible.

## Follow-up work
- None planned.
