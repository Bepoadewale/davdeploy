# ticket911: show a live service's health history, logs and metrics

PR: #911
Branch: operations-read

## Problem / goal
Once a service is deployed, the customer has to open the AWS console to see whether it is up, what it is logging and whether it is failing requests. The goal is to cut what the customer does in AWS, so DavDeploy should show these itself.

## Current repo state
- The lifecycle stops at `APPLIED_HEALTHY`. Nothing reads the running workload's logs or metrics.
- Profile v35's NovaApply ceiling has room for three more action patterns, at 10,030 of 10,240 bytes.

## Research / references used
- The live ECS Express service from the CLI certification. Its log group is `/aws/ecs/davdeploy-<workload>`. Its target groups are named `ecs-gateway-tg-*` and carry the project's `DavDeployProject` tag. Its state names the service and the log group, but not the target groups.
- CloudWatch `GetMetricData`: `AWS/ApplicationELB` `RequestCount`, `HTTPCode_Target_5XX_Count`, `TargetResponseTime`; `AWS/Lambda` `Invocations`, `Errors`, `Duration`.

## Work planned for the PR
- `operations.py`: workload discovery from the stored Terraform state, the read session policy, log, metric and target group readers, and the health history.
- `operations_service.py`: `GET /api/v1/projects/{project_id}/operations?hours=`. Reads run in a `davdeploy-ops-*` session of the deploy role narrowed to reads. An older stack returns `role_update`.
- Profile v36: the spend policy gains the operations allows (logs, metrics, target group tags, and the alarm and topic allows for the follow-up). The ceiling gains `logs:FilterLogEvents`, `cloudwatch:*` and `sns:*`.
- CLI `operations` and MCP `get_operations`.
- Retain the v35 template key before the next publish.

## Acceptance criteria
- A deployed container or function shows its health history, its newest log lines, and its hourly requests, errors and latency. After a teardown, nothing is read.
- The read session can write nothing and reads only DavDeploy's log groups.
- On an older stack, the response names the stack update.

## Acceptance status
Met in unit tests. Live verification follows after the stack update.

## Tests / validation performed
- `.venv/bin/python -m pytest -q tests -p no:cacheprovider`: 3373 passed.
- `make lint`, `make openapi-check`, `scripts/check_doc_conventions.py`: passed.

## Evidence files produced
- `tests/test_operations.py`, `tests/test_cli_mcp_lifecycle.py::test_the_live_service_is_read_from_the_cli_and_mcp`
- `docs/architecture/operations.md`

## Boundaries
- Virtual machines, Kubernetes and static sites show logs and health history only. Their metrics come later.
- Alarms and rollback are separate PRs.

## Follow-up work
- CloudWatch alarms that email the spend-alert recipients. One-click rollback. The frontend page.
