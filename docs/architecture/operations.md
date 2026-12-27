# Operating a live service

*Current as of 27 December 2026.* The read side is described here. Alarms and rollback follow in later PRs.

## What the customer gets

`GET /api/v1/projects/{project_id}/operations?hours=24` returns, for the project's live deployment:

- `health_history`: each finished deploy or teardown, newest first, with its state, error code and time. `healthy` is true for `APPLIED_HEALTHY`.
- `workload`: the kind (`container`, `serverless`, `virtual_machine`, `kubernetes`, `static_site`), its name, its public endpoint and its log groups.
- `logs`: the newest 100 log lines across the workload's log groups in the window, oldest first. Each line is cut at 2,000 characters.
- `metrics`: hourly `requests`, `errors` (server errors) and `latency_ms` (average), with totals. Containers read `AWS/ApplicationELB` for their own target groups. Functions read `AWS/Lambda`.
- `role_update` and `unavailable`: when the customer's stack predates profile v36, the one stack update that allows the reads.

The CLI has `davdeploy operations --project-id … [--hours N]`, and the MCP server has `get_operations`. `hours` is 1 to 168.

## Where the resources come from

`operations.workload_from_state` reads the Terraform state DavDeploy stores for the deployment. It never searches the account. It reads only log groups whose names contain `davdeploy-` and functions named `davdeploy-…`.

ECS Express Mode creates its own target groups, which the state does not name. They carry the project's `DavDeployProject` tag, so `_target_groups` lists the account's target groups and keeps the ones with that tag.

After `DESTROYED_VERIFIED`, nothing is read: the page shows only the health history.

## The session

DavDeploy assumes the deploy role with the session name `davdeploy-ops-<connection>` and the session policy `ops_session_policy`:

- `logs:FilterLogEvents` on `arn:aws:logs:<region>:<account>:log-group:/aws/*/davdeploy-*`;
- `cloudwatch:GetMetricData`, `elasticloadbalancing:DescribeTargetGroups` and `elasticloadbalancing:DescribeTags`, which take no resource.

The session can write nothing.

## The deploy role (profile v36)

The spend policy (`davdeployNovaApplySpend-<connection>`) gains `operations_statements`. These are the allows for the reads above, and for the alarms to come: `cloudwatch:PutMetricAlarm`, `DescribeAlarms`, `DeleteAlarms` and `TagResource` on `alarm:davdeploy-*`, plus the SNS topic actions on `davdeploy-*` topics. No SNS policy-setting action is allowed.

The inline ceiling gains `logs:FilterLogEvents`, `cloudwatch:*` and `sns:*`, which brings it to 10,076 of 10,240 bytes. A ceiling only bounds what the attached policies allow, and CloudWatch has no resource-based policies, so the wildcards widen nothing.
