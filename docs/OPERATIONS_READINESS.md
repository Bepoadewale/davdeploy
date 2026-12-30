# Operations readiness

This runbook is for the hosted DavDeploy control plane. It distinguishes read-only investigation
from state-changing recovery. It does not authorise customer-cloud deployment, queue replay, or
message deletion.

## Current read-only DLQ assessment

Checked 2026-10-28 in `us-east-1`:

- `davdeploy-worker`: zero visible, in-flight, and delayed messages.
- `davdeploy-worker-dlq`: zero visible and in-flight messages.
- `davdeploy-worker-dead-letter` and `davdeploy-worker-errors` alarms: `OK`.
- The worker is deployed with `DAVDEPLOY_MODEL_PROVIDER=bedrock`; the compatibility fix also
  accepts the historic `bedrock-nova` value without broadening allowed providers.

The historic DLQ cause was worker startup rejecting the legacy provider value. See
[`ticket166`](tickets/ticket166.md). This assessment did not receive, replay, change visibility,
delete, or otherwise mutate an SQS message.

## DLQ incident procedure

1. Read queue counts, alarm state, worker configuration, and bounded CloudWatch logs.
2. Classify the failure by code/configuration, dependency, authorization, malformed input, or
   unknown cause. Record message count, time window, and the safe recovery hypothesis.
3. Correct and deploy the smallest fail-closed fix. Prove the worker initializes before proposing
   recovery.
4. Request a separate incident decision naming the exact messages, replay method, expected
   idempotency behavior, rollback, and customer impact.
5. Only after that decision, replay or remove messages. Record the outcome and return alarms to
   normal.

## Incident response

1. Acknowledge the alarm and establish customer impact from the tenant-scoped audit trail.
2. Preserve evidence: alarm state, `X-Request-ID` from the response, deployment commit, and
   redacted logs. The API logs the request ID with the method, route template and status on failed
   responses; it does not log the request body, query string or customer secrets.
3. Stop at the product boundary: do not use customer credentials, execute Terraform, or mutate a
   customer account while diagnosing the control plane.
4. Publish a plain-English status update through the support route. State what is affected, what
   is not affected, next update time, and any customer action required.
5. After recovery, document cause, timeline, safeguards, and follow-up owner.

## Authentication and abuse alerts

The control plane applies a broad API Gateway limit of 25 requests per second with a burst of 50.
Sensitive routes receive lower gateway limits before Lambda, database, email, model, or cloud work
starts: invitations, invitation resend, intents, plan generation, AWS verification, support tickets,
and API credential changes. The Lambda process also has a 60-request-per-minute fallback limit per
runtime instance for non-health requests.

The operations topic receives alarms for repeated API 401, 403, and 429 responses, repeated
Cognito sign-in failures, and Cognito sign-in throttling. A single failed customer sign-in does not
page an operator. Investigate sustained bursts by preserving the time window, request IDs, route
keys, deployment commit, and redacted Cognito/CloudWatch evidence. Do not attempt to identify a
customer from raw authentication data or request their one-time code.

## Backup and recovery drill procedure

Aurora backups and deletion protection are enabled, but restore evidence is not yet recorded.
The live control-plane database is an encrypted, private Aurora PostgreSQL Serverless v2 cluster
named `davdeploy`, with the Data API enabled. Use
[`control-plane-aurora-restore-drill.sh`](../scripts/control-plane-aurora-restore-drill.sh) for
this cluster; the separate App Runner runtime script describes a different runtime foundation.
Before a drill, obtain explicit approval because it creates a billable recovery cluster and writer.

1. Run `preflight` with the expected account and region set. It verifies that Aurora point-in-time
   recovery is enabled and records the latest restorable time for the run.
2. Review the fixed target names in the script. `restore-drill` creates
   `davdeploy-control-plane-restore-drill` and
   `davdeploy-control-plane-restore-drill-1`; it never replaces the live cluster.
3. The script restores to Aurora's latest restorable point in time, then uses the Data API for
   read-only fingerprints of schema version and core organization, user, project, plan, run, audit,
   support-ticket and lifecycle-request IDs. It records a match, restore time objective (RTO), and
   recovery point objective (RPO) based on the latest-restorable-time lag at drill start in a
   mode-0600 report.
4. A mismatch leaves the restore target in place for investigation and fails the drill. A match is
   evidence for those fingerprints, not a row-by-row application-level or end-to-end API check.
5. Review the report and actual AWS cost. Obtain explicit approval for the exact two-resource
   cleanup before running the script's `cleanup` operation. Cleanup verifies the restore tags,
   waits for both resources to be absent, and retains the local report for evidence.

Example, with values supplied through the operator's secure environment rather than committed:

```bash
./scripts/control-plane-aurora-restore-drill.sh preflight
export CONFIRM_CONTROL_PLANE_RESTORE=RESTORE_DAVDEPLOY_CONTROL_PLANE_PITR
./scripts/control-plane-aurora-restore-drill.sh restore-drill
```

After reviewing the exact restore IDs and report, cleanup requires
`CONFIRM_CONTROL_PLANE_RESTORE_DELETE=davdeploy-control-plane-restore-drill,davdeploy-control-plane-restore-drill-1`.

References: [AWS CLI restore to point in time](https://docs.aws.amazon.com/cli/latest/reference/rds/restore-db-cluster-to-point-in-time.html)
and [Aurora point-in-time recovery](https://docs.aws.amazon.com/AmazonRDS/latest/AuroraUserGuide/aurora-pitr.html).

## Customer data lifecycle requests

Workspace administrators can create an export or deletion request from Settings. The authenticated
`GET /api/v1/data-lifecycle` endpoint shows only that organization's request records. Export
requests are processed by the durable worker and become `READY` only after the private S3 object,
version, encryption and checksum are verified; the workspace administrator gets a 15-minute
download link. Current export objects become eligible for lifecycle expiration after seven days and
noncurrent versions after one day; S3 expiration is asynchronous. Deletion requests remain
`AWAITING_CONFIRMATION` until an administrator types the workspace-specific phrase. The durable
worker then removes validated tenant database rows and exact S3 object versions, checks that the
scoped inventory is empty, and leaves an anonymised tombstone with the stated log/backup retention
exceptions. A `FAILED` request is not a completion receipt. Live hosted verification remains
pending. Follow [`customer-data-lifecycle.md`](customer-data-lifecycle.md).

## Support handoff

- `support@davdeploy.tech`: customer questions, access issues, and incident contact.
- `notify@davdeploy.tech`: invitations, plan notifications, and security notices; replies route
  to support.
- A support report should include workspace name, approximate time, page/action, safe request ID
  if shown, and a screenshot with tokens, codes, account IDs, and secret values redacted.
- Support must not request AWS access keys, GitHub App private keys, Terraform state, or Cognito
  verification codes.

## Boundaries

Customer deployments run through exact-plan approval, the customer's deploy role and a verified
teardown ([implementation status](IMPLEMENTATION_STATUS.md)). This runbook covers the control
plane and customer support. Failures inside a customer's account are reported to the customer with
the failing step and what they can do (for example `ACCOUNT_QUOTA`, or an outdated deploy role stack).
