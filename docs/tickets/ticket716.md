# ticket716: Add API access-log investigation context

PR: #716
Branch: `feat/api-access-log-context-20261224`

## Problem / goal

Unauthorized API bursts cannot currently be attributed or investigated by request path because the access log omits the caller and request context.

## Current repo state

The HTTP API gateway emits a JSON access log with request ID, route key, status and integration error to a 30-day log group. JSON status filters power existing alarms.

## Research / references used

- [AWS HTTP API logging variables](https://docs.aws.amazon.com/apigateway/latest/developerguide/http-api-logging-variables.html): method, path, immediate source IP and user agent are available context values.
- Read-only CloudWatch inspection found 4,552 gateway log events in the 30 days ending 2026-12-23 UTC. Source IP is the immediate connection, which may be a proxy rather than the original caller.
- [AWS API Gateway logging cost guidance](https://catalog.workshops.aws/awscff/en-US/playbooks/networking/apigateway/2-cost-optimization) documents volume-based log charges.

## Work planned for the PR

Add IP, method, path and user agent to the existing access log, preserving status and metric filters. Do not add request bodies, cookies, query strings or authorization headers.

## Acceptance criteria

- [x] Add the four supported context fields to the existing log format.
- [x] Keep 30-day retention, status fields, alarms and notification actions unchanged in the proposed configuration.
- [x] Run focused validation and required CI, and record results.
- [ ] After deployment, send a controlled unauthorized request whose user agent contains a quote; verify the resulting log is valid JSON and matches the 401 filter. Revert the logging change if either check fails.

## Acceptance status

The configuration, focused validation and required CI passed. Production verification remains pending.

## Tests / validation performed

- `terraform fmt -check infrastructure/terraform/serverless-control-plane/main.tf`: passed.
- `.venv/bin/python -m pytest -q tests/test_serverless_runtime.py -k 'api_access_log_context or serverless_stack_manages_logs_and_actionable_alarms or serverless_stack_limits_sensitive_routes_before_application_work'`: 3 passed.
- `GITHUB_EVENT_NAME=pull_request GITHUB_PR_NUMBER=716 PR_AUTHOR=Bepoadewale python3 scripts/check_doc_conventions.py`: passed.
- `git diff --check`: passed.
- AWS `logs test-metric-filter` with simulated expanded 401 and 200 events: only the 401 matched. This does not verify real API Gateway interpolation or escaping.
- GitHub Actions run 51520389500: all eight checks passed, including the policy, Terraform security and integration checks.

## Evidence files produced

None. No customer workload test is planned.

## Boundaries

This records the immediate source address, not necessarily the end-user address when a proxy is in use. Request paths and IP addresses can be sensitive; retain existing log access controls and 30-day retention. Do not log credentials or request bodies.

## Follow-up work

Inspect subsequent access events to distinguish client failures from scanning, if needed. The hosted quote test is required before treating JSON metric coverage as verified.
