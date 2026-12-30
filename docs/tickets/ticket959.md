# ticket959 — Release 6: cost visibility and usage management

PR: #959
Branch: `codex/paid-readiness-release-6`

## Problem / goal

Complete backend Release 6 tasks B13, B15 and BD8 from
[`docs/PAID_CUSTOMER_READINESS.md`](../PAID_CUSTOMER_READINESS.md), coordinated with frontend
Release 6 tasks F6 and F16. Keep modelled cost, AWS-reported charges and commercial entitlements
distinct.

## Current repo state

- Plan reviews have estimated monthly ranges and cost components, but estimates have not been
  compared with actual AWS charges for representative workloads.
- The spend-limit endpoint can read this month's AWS budget actual and forecast, but the comparison
  to a plan estimate is not yet presented as traceable evidence.
- Workspace subscriptions store a trial state, expiry and limits. The current API does not enforce
  those limits at operation admission; usage records are not an atomic entitlement claim.
- Payment processing is not configured and is outside this release.

## Research / references used

- [`docs/PAID_CUSTOMER_READINESS.md`](../PAID_CUSTOMER_READINESS.md) — canonical 58-task release plan.
- [`docs/architecture/usage-and-entitlements.md`](../architecture/usage-and-entitlements.md) —
  tenant and admission boundary.
- [`docs/architecture/spend-limits.md`](../architecture/spend-limits.md) — AWS budget and spend
  data contract.
- [`docs/DEVELOPMENT_WORKFLOW.md`](../DEVELOPMENT_WORKFLOW.md) — CI-first verification and PR
  workflow.

## Work planned for the PR

- Establish traceable estimate-to-actual evidence, preserving period, source, pricing coverage,
  assumptions, exclusions and billing delay. Missing actuals remain unavailable.
- Enforce configured trial/subscription limits for expensive operations with a durable atomic,
  tenant-scoped admission claim; cover expiry, concurrent requests, idempotency and failure paths.
- Update cost and entitlement documentation to state that modeled estimates are not bills or hard
  spend caps, and that AWS budget alerts are not product entitlement enforcement.
- Add representative pricing and admission contracts. Do not claim live comparison without
  verified AWS billing evidence.

## Acceptance criteria

| Task | Acceptance criterion | Status |
|---|---|---|
| B13 | Representative estimates can be compared to actual AWS charges with a traceable source and matching billing window. | Pending implementation and evidence. |
| B15 | Configured trial/subscription quotas gate expensive operation admission atomically and tenant-safely, including concurrent requests and expiry. | Pending implementation and CI. |
| BD8 | Estimate scope, uncertainty, exclusions and the separation from AWS alerts/spend enforcement are documented. | Pending documentation review. |
| Paired frontend | F6/F16 label estimate, actual and forecast distinctly; actual values appear only with supporting billing evidence. | Frontend PR #141 pending. |

## Acceptance status

Bootstrap only. Release 6 is not implemented or verified.

## Tests / validation performed

- No local test suite was run.
- Full GitHub Actions CI and paired frontend acceptance are required before this PR is review-ready.
- Live AWS bill reconciliation is not claimed until actual evidence is available and verified.

## Evidence files produced

- [`docs/test/test959.md`](../test/test959.md) — CI, pricing evidence and execution boundaries.
- [`docs/RELEASE_6_COST_VISIBILITY.md`](../RELEASE_6_COST_VISIBILITY.md) — coordinated release scope.

## Boundaries

- No customer AWS resources are created or changed for this release.
- Billing reads are distinct from infrastructure changes; no plan is approved or applied by this PR.
- Subscription writes remain owned by the configured billing/operator boundary; workspace admins may
  not grant themselves higher limits.
- This release does not configure payment collection or claim a hard limit on AWS charges.

## Follow-up work

- Complete B13, B15 and BD8 in this candidate and coordinate with frontend PR #141.
- If customer-account billing evidence is unavailable, keep B13 explicitly open and report the
  exact source needed rather than substituting fixture data for actual charges.
