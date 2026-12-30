# Release 6 — cost visibility and usage management

Coordinate backend tasks B13, B15 and BD8 in this pull request, paired with frontend Release 6
tasks F6 and F16.

The release must keep three different facts distinct: a modelled monthly estimate, current-month
AWS charges reported by the customer's account, and a subscription/trial entitlement. An estimate is
not a bill or a hard spend cap. AWS Budgets and Cost Explorer data may arrive late and must retain
their source and time window.

## Current evidence

- Plan reviews contain a modelled monthly range and cost components. The range is not reconciled to
  actual AWS charges for representative workloads.
- The project spend-limit response now identifies AWS Budgets as the source, labels the period as
  the current month and includes the DavDeploy retrieval time. AWS charge-data delay remains
  possible, and live estimate-to-actual reconciliation is not proven.
- Workspace subscriptions now have a durable admission ledger. Nova plan requests, repository
  analysis and execution admission use the configured entitlement caps; Postgres CI is being added
  to prove concurrent requests cannot oversubscribe them.
- Payment collection is not configured and is outside this release.

Cost-source and comparison limits are documented in
[`docs/architecture/cost-estimates.md`](architecture/cost-estimates.md). AWS Budget actual charges
are project-tagged month-to-date values, not revision-level billing evidence.

## Entitlement window

The default trial lasts 14 days and has cumulative caps of 25 Nova plan requests, 25 repository
analyses and 10 execution jobs. Usage starts a new window when the trusted billing/operator
boundary updates the subscription. There is no inferred monthly reset or payment collection.
Missing or invalid metric limits deny that operation. The customer-facing response identifies the
limited metric and does not imply that AWS spending is capped.

Admission locks the organization's subscription row, checks trial state and expiry, counts durable
admissions since the current entitlement update, and writes the new claim in the same transaction
as its queued work. Database rollback leaves no charge for the failed transaction. Stable request
keys make Nova plan and cloud execution retries idempotent; repository analysis requests are each
counted separately. The implementation depends on PostgreSQL row locking in hosted operation.

## Exit criteria

- Estimate evidence identifies coverage, assumptions, exclusions, source and uncertainty.
- A displayed comparison pairs a plan estimate with actual customer-account charges only when the
  period and source are known; missing or delayed billing data stays explicitly unavailable.
- Expensive operation admission enforces the configured trial/subscription limits atomically and
  tenant-scoped, without allowing concurrent requests to oversubscribe a limit.
- CI includes representative model-versus-actual comparison fixtures and admission race/expiry
  contracts. Live actual-charge comparison remains unclaimed until supported AWS billing evidence
  is available.
