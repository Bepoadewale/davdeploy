# Operating a live service

*Current as of 27 December 2026.*

## What the customer gets

`GET /api/v1/projects/{project_id}/operations?hours=24` returns, for the project's live deployment:

- `health_history`: each finished deploy or teardown, newest first, with its state, error code and time. `healthy` is true for `APPLIED_HEALTHY`.
- `workload`: the kind (`container`, `serverless`, `virtual_machine`, `kubernetes`, `static_site`), its name, its public endpoint and its log groups.
- `logs`: the newest 100 log lines across the workload's log groups in the window, oldest first. Each line is cut at 2,000 characters.
- `metrics`: hourly `requests`, `errors` (server errors) and `latency_ms` (average; across target groups, the slower), with totals. Containers read `AWS/ApplicationELB` for their own target groups. Functions read `AWS/Lambda`.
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

## Alarms

After each deploy reaches `APPLIED_HEALTHY`, and whenever the spend limit's alert emails change, DavDeploy brings the project's CloudWatch alarms in step (`operations.sync_alarms`):

- Containers get `<prefix>-server-errors` (target 5XX count of 5 or more in 5 minutes) and `<prefix>-unhealthy` (no healthy task for 10 minutes). Each is one metric-math series summed over all the service's target groups. ECS Express keeps a standby target group beside the serving one, and a per-group alarm fired for the standby, which never has a healthy task (seen live).
- Functions get `<prefix>-function-errors-N` (5 or more errors in 5 minutes).
- `<prefix>` is `davdeploy-ops-<first 20 hex of sha256(project_id)>`.
- Every alarm notifies the SNS topic `<prefix>-alerts`, both when it fires and when it recovers. The topic emails the spend limit's alert addresses. **AWS sends the emails, never DavDeploy.** Each address first gets an AWS confirmation email, and alerts start once it is confirmed.
- Removed addresses are unsubscribed. Stale alarms are deleted. With no recipients there are no alarms.
- After `DESTROYED_VERIFIED`, the alarms and the topic are deleted.
- A failed sync never fails the apply or the spend limit save.

The sync runs in a `davdeploy-ops-*` session whose policy (`ops_session_policy(..., alarms=True)`) adds the alarm writes on `alarm:davdeploy-ops-*` and the topic actions on `davdeploy-ops-*` in the deployment's region. The read session adds only `cloudwatch:DescribeAlarms`, so the page can show each alarm's state (`alarms` and `alarm_recipients` in the response).

## Rollback

`POST /api/v1/projects/{project_id}/rollback` (with an `Idempotency-Key`; CLI `davdeploy rollback`, MCP `rollback`) plans the previous healthy deploy again. That is the most recent `APPLIED_HEALTHY` apply other than the latest one since the last teardown, skipping any with the build and settings that already run. The new plan request takes that deploy's `source_artifact_run_id` and `app_settings`, and records `rollback_of_apply_run_id`, which the plan runner validates. Every other binding (permission versions, custom domain, plan mode) is current.

The plan goes through the same review, preflight and approval as any plan. A replan of a rollback keeps the earlier settings rather than rebinding the current ones.

Boundaries: a secret that was deleted since the earlier deploy fails the apply, as any missing secret does. A replan forced by newer permission versions plans the current build and settings.

## When a deploy or packaging fails

A failed run says what went wrong and what to change, in the same words in the website, CLI and MCP:
- **Deploy (#934):** when a container service never becomes healthy, the deploy build reads the service's ECS events with the apply session. It records fixed facts, such as `ECS service tasks failed health checks path=/healthz port=8080 codes=404`. The run's `error_summary` and `failure_guidance` then name the path, port and status, and point to the [health-check path](app-settings.md#health-check-path) and the Dockerfile's `EXPOSE`.
- **Packaging (#935):** the image and site builds print a `DAVDEPLOY_STEP` marker before each step. After a failure, the API reads only that build's log stream for the markers, Docker's one-line failure and the Lambda packager's refusal (`packaging_failures.py`). The run's `failure_reason` names the failed step and how to fix it. URLs and control characters are removed.
- **Access:** the log read is the API role's managed policy `davdeploy-api-packaging-logs`, created by `terraform-operations-bootstrap` (#936). The API role's inline policies are at IAM's 10,240-byte limit, so new grants go in managed policies.
