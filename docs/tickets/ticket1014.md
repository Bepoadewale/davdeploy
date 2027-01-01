# ticket1014: external uptime checks of the site and API

PR: #1014
Branch: uptime-checks

## Problem / goal
Nothing outside DavDeploy watched whether the site or the API was reachable. An outage would only be noticed when a customer complained.

## Current repo state
- CloudWatch alarms covered Lambda errors and similar internal signals only.

## Research / references used
- Route 53 health checks (`HTTPS_STR_MATCH`, 30-second interval, checkers in chosen regions). Their `HealthCheckStatus` metric is published in us-east-1.
- The Terraform apply role has no Route 53 permissions, so the checks are kept in an idempotent operator script rather than by widening that role.

## Work planned for the PR
- `scripts/ops/ensure_uptime_checks.py` creates or updates two checks:
  - `davdeploy-site`: https://davdeploy.tech/ must contain "DavDeploy";
  - `davdeploy-api`: https://api.davdeploy.tech/healthz must contain `"status":"ok"`.
  Both run from us-east-1, us-west-2 and eu-west-1 and fail after 3 consecutive failures.
- Alarms `davdeploy-site-down` and `davdeploy-api-down` notify the `davdeploy-operations` SNS topic on failure and on recovery.

## Acceptance criteria
- Both checks are healthy from every checker, and both alarms exist and notify the operations topic.

## Acceptance status
Met live. See docs/test/test1014.md.

## Tests / validation performed
- Script run against the account; `get-health-check-status` read afterwards.

## Evidence files produced
- docs/test/test1014.md.

## Boundaries
- Alerts go to the topic's existing email subscription. SMS needs a phone number subscribed to the topic.

## Follow-up work
- Subscribe an SMS number if wanted.
