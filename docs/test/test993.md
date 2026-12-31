# test993 — live acceptance of Releases 1, 2, 3, 4 and 6, and deploy on push

Date: 2026-12-31
Execution type: Real hosted control plane and real customer AWS resources in the owner workspace's verified connection; every workload created here was torn down and verified destroyed.
Customer repository: `Bepoadewale/fitness-backend` (fixture branches), `Bepoadewale/go-app` (main, `fixture/sign-in`, a temporary `push-deploy-check` branch, since deleted).
Commit: main at `34f756b` (#992). #984–#992 were each deployed through the protected canary, plan and exact apply (last apply run 53046003776).
AWS account: the owner workspace's connected account (654654474502).
AWS region: `eu-west-1` for workloads, `us-east-1` for the control plane.

Releases 5 (an unfamiliar first-time user) and 8 (a real paid pilot) need real people and were not attempted.

## Resources created

Customer workloads in eu-west-1, each created through a reviewed, approved plan:
- two-database serverless API: 28 resources;
- sign-in container: 15;
- go-app push-deploy container: 13;
- interruption drills: 20 planned each (a run's partial creates noted below).

A disposable second workspace: an example.com Cognito test user and its organization. A review-only fitness-backend project: no AWS resources.

## Commands executed

All through the hosted API with the product's lifecycle client, as the owner or the test user, from job scripts:
- `cert_eu.py` (serverless-two-databases, container-signin);
- `push_live.py` (deploy, webhook, push, watch, off, teardown);
- `iso_sweep.py` and `limits_check.py` (Release 3);
- `revoke_drill.py`, `lifecycle_drill.py` and `interrupt_drill.py` (Release 4).

Read-only checks: Cost Explorer `get-cost-and-usage` grouped by usage type for eu-west-1, CloudWatch Logs searches, CodeBuild build reads and Aurora Data API queries.

Each fix PR ran the full test suite (3714 to 3752 passed) and `make lint`, and was deployed by the protected canary, plan and exact apply.

## Observed result

### Precondition

The owner workspace's trial had ended on 2026-11-15, which blocked every new plan (test977). With the owner's approval its subscription was set ACTIVE (`pilot-operator`, 100 plans / 100 analyses / 100 applies). The API then reported ACTIVE.

### Release 1 and 2 — a fresh hosted plan and a two-database workload

Fixture `fixture/serverless-two-databases` (Lambda API, PostgreSQL and DynamoDB), eu-west-1, budget $350:

- First attempt refused at pricing (`dynamodb_usage_resource_mismatch`): the default DynamoDB usage was keyed to the wrong table address when PostgreSQL was planned beside DynamoDB. Fixed in #984.
- Plan 7ac88165: 28 creates, pricing COMPLETE, high $241.72 a month. Permission check PASSED.
- Apply: APPLIED_HEALTHY in about 9 minutes. Destroy: DESTROYED_VERIFIED.

The full pinned fitness-backend composition (Cognito, PostgreSQL, Valkey, S3, SQS worker at commit `05fa2e35`), review only, us-east-1:

- The review revision proposed App Runner with only the application, secrets and monitoring. None of the requested data services, worker or sign-in appeared, and the summary did not say they were dropped.
- Plan generation (run e0dd74b2) was refused `PLAN_POLICY_DENIED` by 12 checks, among them `container_definition_invalid`, `container_worker_role_invalid`, `iam_data_resource_unbounded`, `iam_secret_value_read_unbound` and `s3_secure_transport_policy_incomplete`. Nothing was approved or created.
- **Not certified.**

### User sign-in (#949)

go-app `fixture/sign-in` as a container with its own Cognito user pool:

- First attempt: the permission check found `sts:GetCallerIdentity` missing. The check still probed an action the container session no longer needs; fixed in #986.
- Re-run: 15 creates, APPLIED_HEALTHY. `GET /home` 200. `POST /signin-check`: `sign_up_status 200`, `user_sub_returned true`, then sign-in `UserNotConfirmedException`. That is the expected result for an address that has not confirmed its email.
- Destroy: 15 deletes, DESTROYED_VERIFIED.

### Release 3 — tenant isolation and shared limits

A second, disposable workspace (example.com test user, its own organization) against the owner's:

- Isolation sweep: 92 routes that take an identifier and 22 list routes, called by each tenant with the other's IDs. 0 differences: every foreign ID was refused or absent.
- Shared limits: 20 concurrent repository analyses (8 at a time; at 30 at a time Lambda's account concurrency of 10 throttled with 503). Result: 15 accepted and 5 refused with 429 `subscription_entitlement_denied` once the workspace reached its 25. The owner's counters did not move.
- Note: in the throttled run, 10 claims were recorded but only 9 successes were returned. One admitted request's response was lost behind a 503. The claim stands; the client sees a retryable error.

### Release 4

#### B11 — access revocation

Connection 1d390254 was created through the quick-create link and VERIFIED. `DELETE` → 204; a later `GET` → 403; the stack reached DELETE_COMPLETE and its role is gone (NoSuchEntity). The connection's ExternalId secret was left behind; since #985, disconnect deletes it.

#### B10 — export and deletion

- The first export failed `EXPORT_STORAGE_ERROR`: the API role lacked `s3:GetObjectVersion` on the export bucket. Fixed in #985 (bootstrap applied).
- Export 8944ade2: READY in 12 s; download 200, 70,804 bytes. It holds only that workspace's rows: no owner ID, no password or TOTP secret.
- Deletion: a wrong confirmation phrase → 409; the right one → COMPLETED with 124 rows deleted. Afterwards the organization is a tombstone, the user's `GET /me` is 403 and the listed retained exceptions are reported.
- Left behind: 3 versions of the earlier failed export and the ExternalId secret. Since #987, deletion sweeps the workspace's export prefix and its audit-derived secrets. The leftovers from this run were removed by hand.

#### B12 — incident routing

Four real alarms fired during the run (forbidden-burst, api-gateway-5xx, throttled-burst, worker-errors). SNS published 4 and delivered 4 to the confirmed operator address, 0 failed. A response's `X-Request-ID` matched exactly one structured log line with method, route template and status. The probe's query string was not logged.

#### B8 — interrupted-run recovery

The serverless-data fixture in eu-west-1. The drill stops the apply build about 60 s after it starts, then plans and applies again and tears down.

- Run 1: the apply went to `RECONCILIATION_REQUIRED` / `APPLY_BUILD_FAILED`, which is correct. Recovery was blocked by three defects, each fixed and deployed:
  - The stopped build's Terraform lock stayed for the credential's hour (#989). A retried plan run then stranded it for good (#990).
  - The stopped build's final state write was refused, so its five resources were created outside the state. Recovery hit AlreadyExists, and the five orphans were deleted by hand (#991, #992).
- Run 2, after #991: the build was stopped before it created anything. Its final write was still refused ("endpoint requires auth"): CodeBuild says STOPPED before the worker records the failure. Fixed in #992.
- Run 3, after #992: the stopped build created a table, a bucket, a role, a log group and an HTTP API, then was ended 13 s later. There were no log lines and no state request after the stop: CodeBuild gave it no shutdown window. The recovery plan (after the 5-minute window) again planned all 20 creates, and its apply failed `APPLY_BUILD_FAILED`. The teardown destroyed what the recovery had added (DESTROYED_VERIFIED). The five orphans were checked to be empty and deleted by hand.
- **B8 is not accepted.** Detection, reporting, lock recovery and graceful-stop state saving now work. A build ended without a shutdown window still leaves resources outside the state. Recovery needs a step that adopts or removes what a stopped build created.

### Release 6 — estimate against the bill

The go-app ECS Express service ran in eu-west-1 from 28 December. Cost Explorer for 29 and 30 December, per day:

| Usage | Billed | Estimated |
|---|---|---|
| Load balancer hours | 24 | 24 |
| Public IPv4 address-hours | 72 | 72 |
| Fargate GB-hours | 12 | 12 |
| Fargate vCPU-hours | 6.000 | 6.144 |
| CloudWatch alarms | 5 alarms' worth | 2 |

- The vCPU line priced ECS CPU units as millicores (1024 units = 1 vCPU); fixed in #988.
- The estimate also omits the service's rollback alarm and DavDeploy's two operations alarms, about $0.30 a month; recorded, not fixed.
- Daily bill $1.26–1.30, against the estimate's zero-traffic floor of $38.20 a month ($1.27 a day).

### Deploy on push (#944)

go-app with a GitHub push hook:

- Push 3: correctly waited for approval, because DavDeploy's own permission versions had changed since the last deploy. Its permission check failed on the `sts:GetCallerIdentity` probe until #986 was deployed. It was then approved: APPLIED_HEALTHY, and the page showed `push-check-3`.
- Push 4: planned and deployed with no person involved ("the plan only replaces the image or settings"): APPLIED, healthy, the page showed `push-check-4`.
- Then the hook was removed, the service destroyed (DESTROYED_VERIFIED) and the test branch deleted.

## Teardown

Every workload project was destroyed through DavDeploy (DESTROYED_VERIFIED): two-database, sign-in, the go-app push service and the drill teardowns. Resources removed by hand were each checked to be empty first:

- the 5 orphans of drill run 1 and the 5 of run 3;
- the iso tenant's 3 export versions, ExternalId secret and Cognito test user.

A final eu-west-1 sweep found no table, function, API, ECS service, database, cache, user pool, load balancer, instance, bucket or address, only the empty default ECS cluster. The GitHub push hook and the `push-deploy-check` branch were deleted.

## Final boundary

Open:

- Release 2: the full pinned fitness-backend composition.
- Release 5 and Release 8: need real people.
- Release 4 B8: a build ended without a shutdown window leaves resources outside the state.
- The full fitness-backend request: its review summary does not say which requested services the selected profile drops.
- Release 6: alarms the service creates beyond its two target-tracking alarms are not estimated.
