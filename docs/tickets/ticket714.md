# PR 714: Reduce unauthorized API alarm noise

## Goal and current state

The production API alarm sends an email after 10 HTTP 401 responses in five minutes. Recent short bursts have caused repeated notifications. Keep email delivery enabled while reserving the alarm for larger bursts.

## Research and references

Read-only CloudWatch inspection on 2026-12-23 found 34 alarm transitions since December 3. A scan of five-minute metric buckets from November 24 through December 23 found one bucket at or above 50: 66 responses on December 22. The requester identities and paths are not present in the current access logs. The change deliberately reduces sensitivity to smaller unauthorized bursts.

## Work and acceptance criteria

- [x] Raise only the unauthorized-response threshold from 10 to 50 in five minutes.
- [x] Keep the existing notification action and other alarms unchanged in the configuration.
- [ ] Validate the change locally and through required CI; record commands and results.
- [ ] Review a saved production plan before any deployment; do not apply destructive or unrelated changes.

## Validation and evidence

- `terraform fmt -check infrastructure/terraform/serverless-control-plane/main.tf`: passed.
- `/Users/adewale/Projects/davdeploy/.venv/bin/python -m pytest -q tests/test_serverless_runtime.py -k 'serverless_stack_manages_logs_and_actionable_alarms or serverless_stack_limits_sensitive_routes_before_application_work'`: 2 passed.
- `git diff --check`: passed.
- Required GitHub CI and production verification: pending. No customer workload test is planned.

## Boundaries and follow-up

The change does not identify the source of the requests. Add privacy-conscious request context separately if investigation remains necessary. Production must be verified after deployment.
