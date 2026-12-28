# ticket934: say why a container service never became healthy

PR: #934
Branch: explain-failed-service-create

## Problem / goal
A container deploy whose app doesn't answer `/healthz` fails with only `Terraform aws_ecs_express_gateway_service.service creating ECS` and no guidance. Every client then shows "The apply did not complete successfully". The real cause (tasks failing the load balancer's health check at that path, with HTTP 404) is in the ECS service's events. `go-app` failed this way in the browser certification.

## Current repo state
- The apply build reduces Terraform output to fixed-vocabulary diagnostics; `apply_failure_view` only maps AWS error codes.

## Research / references used
- ECS service event text: "(service x) (port N) is unhealthy in (target-group ...) due to (reason Health checks failed with these codes: [404])", and "is unable to consistently start tasks successfully".
- The apply session policy already allows `ecs:DescribeServices` on the tenant's service (`nova_apply_access.py`).

## Work planned for the PR
- **Build:** when a container service create fails, read that service's events with the apply session. Reduce them to fixed-vocabulary facts that hold no names, ARNs or task IDs. The path is the plan's own validated health path:
  - `ECS service tasks failed health checks path=/healthz port=8080 codes=404`
  - `ECS service tasks failed to start`
- **Control plane:** the dispatcher accepts only those exact shapes. `apply_failure_view` turns them into guidance (`APP_HEALTH_CHECK_FAILED`, `APP_FAILED_TO_START`, or `APP_NOT_HEALTHY` when the events said nothing). The guidance names the path, the port and the HTTP status, and how to set the health-check path.
- The run's `error_summary` is now that first guidance, so the website, CLI and MCP all say why.

## Acceptance criteria
- A health check failure names the path, port, status and the fix.
- The recorded lines stay fixed vocabulary.

## Acceptance status
Met in tests. Live: a container deploy with the default `/healthz` path, from a repository that doesn't serve it.

## Tests / validation performed
- `.venv/bin/python -m pytest -q tests -p no:cacheprovider`: 3429 passed.
- `make lint`: passed.

## Evidence files produced
- `tests/test_nova_apply_codebuild.py`, `tests/test_nova_apply_failures.py`

## Boundaries
- ECS services only (container, worker, cache, database variants). VM and EKS health failures are reported by DavDeploy's own health gate.

## Follow-up work
- The website shows the guidance in its own words (frontend).
