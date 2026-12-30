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
- The project spend-limit endpoint can return AWS budget actual and forecast amounts, but the UI
  does not yet present a traceable estimate-versus-actual comparison.
- Workspace subscriptions store trial state and limits. The API does not enforce those limits at
  expensive operation admission; `UsageRecord` is not a durable atomic entitlement claim.
- Payment collection is not configured and is outside this release.

## Exit criteria

- Estimate evidence identifies coverage, assumptions, exclusions, source and uncertainty.
- A displayed comparison pairs a plan estimate with actual customer-account charges only when the
  period and source are known; missing or delayed billing data stays explicitly unavailable.
- Expensive operation admission enforces the configured trial/subscription limits atomically and
  tenant-scoped, without allowing concurrent requests to oversubscribe a limit.
- CI includes representative model-versus-actual comparison fixtures and admission race/expiry
  contracts. Live actual-charge comparison remains unclaimed until supported AWS billing evidence
  is available.
