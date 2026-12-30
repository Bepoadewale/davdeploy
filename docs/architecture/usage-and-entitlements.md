# Workspace usage and subscription entitlements

DavDeploy separates three controls:

- **Operation entitlements** limit DavDeploy work for a workspace.
- **AWS Budgets** emails the customer's selected recipients about AWS charges and forecasts.
- **Modeled prices** estimate a workload's monthly AWS cost before deployment.

An operation entitlement is not an AWS spend cap. A workspace can still incur AWS charges in its
own account; AWS Budgets alerts do not stop resources.

The domain also contains typed `UsageEvent` and `Entitlement` contracts with tenant, unit,
correlation and policy-window metadata. The local `EntitlementEnforcer` remains a deterministic
contract/demo implementation; hosted API admission uses the durable subscription ledger described
below. Neither path charges a card or calculates an invoice.

## Default trial and subscription state

A workspace's first subscription record is a 14-day `TRIAL` with cumulative limits of 25
`plans_created`, 25 `repository_analyses` and 10 `execution_jobs`. An `ACTIVE` subscription uses
the limits written by the trusted billing/operator boundary. Workspace administrators cannot
grant themselves a paid state or increase limits. A missing or malformed limit denies that metric.
Expired trials and non-active states cannot admit new work.

Limits count admissions from the subscription's latest update. An authorized subscription update
starts a new usage window; DavDeploy does not assume that a limit renews monthly. Payment collection
and automatic renewals are not configured.

## Admission and replay behavior

`subscription_operation_admissions` is the durable usage ledger. Each claim is scoped by organization,
metric and idempotency key. The API locks the organization's subscription row before it checks the
current total and inserts a claim. Hosted PostgreSQL serializes simultaneous claims on that row, so
two requests cannot both consume the final unit. The admission and queued work share a transaction;
rollback removes the claim.

Nova plan requests and exact-plan apply requests reuse their existing request idempotency keys.
Cloud execution admission is keyed by the durable run ID. Repository analysis requests are counted
individually because the current read endpoint does not accept an idempotency key. These limits
protect DavDeploy operations; they do not guarantee that each admitted operation will succeed.

Quota exhaustion returns HTTP 429 with the limited metric and configured limit. An expired trial or
inactive subscription returns HTTP 403. The interface should show the response plainly and direct
the workspace administrator to contact DavDeploy; it must not suggest that waiting a fixed interval
will reset a cumulative entitlement.

## Audit and verification

Every accepted claim creates a `subscription.operation_admitted` audit event without storing the
raw idempotency key. The hosted CI PostgreSQL service runs the concurrent-admission contract in
addition to the SQLite API tests. A local SQLite run does not prove PostgreSQL row-lock behavior.

## Related controls

- [`spend-limits.md`](spend-limits.md) — AWS budget alert behavior and billing-data provenance.
- [`../RELEASE_6_COST_VISIBILITY.md`](../RELEASE_6_COST_VISIBILITY.md) — coordinated Release 6 scope.
