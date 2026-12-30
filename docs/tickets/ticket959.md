# ticket959 — Release 6: cost visibility and usage management

PR: #959
Branch: `codex/paid-readiness-release-6`

## Problem / goal

Complete backend Release 6 tasks B13, B15 and BD8 from
[`docs/PAID_CUSTOMER_READINESS.md`](../PAID_CUSTOMER_READINESS.md), coordinated with frontend
Release 6 tasks F6 and F16. Keep modelled cost, AWS-reported charges and commercial entitlements
distinct.

## Current repo state

- Plan reviews have estimated monthly ranges and cost components; the project spend view separates
  the full-month range from AWS Budget actuals and forecast.
- The spend-limit endpoint now returns actual and forecast amounts with AWS Budgets as the source,
  a current-month window and a DavDeploy retrieval timestamp. A read-only cross-check mapped one
  project budget to its plan, but that project has no successful applied execution; its charges do
  not establish a representative estimate-to-bill comparison.
- Workspace subscriptions now have durable operation admissions, transactional quota checks and
  audit records. PostgreSQL concurrency contracts and the full CI matrix passed hosted run
  `52666167134` on the code candidate.
- Payment processing is not configured and is outside this release.

## Research / references used

- [`docs/PAID_CUSTOMER_READINESS.md`](../PAID_CUSTOMER_READINESS.md) — canonical 58-task release plan.
- [`docs/architecture/usage-and-entitlements.md`](../architecture/usage-and-entitlements.md) —
  tenant and admission boundary.
- [`docs/architecture/spend-limits.md`](../architecture/spend-limits.md) — AWS budget and spend
  data contract.
- [`docs/architecture/cost-estimates.md`](../architecture/cost-estimates.md) — estimate scope,
  pricing evidence and limits of comparing modeled prices with AWS billing.
- [`docs/DEVELOPMENT_WORKFLOW.md`](../DEVELOPMENT_WORKFLOW.md) — CI-first verification and PR
  workflow.

## Work planned for the PR

- Establish traceable estimate-to-actual evidence, preserving period, source, pricing coverage,
  assumptions, exclusions and billing delay. Missing actuals remain unavailable.
- Enforce configured trial/subscription limits for expensive operations with a durable atomic,
  tenant-scoped admission claim; cover expiry, concurrent requests, idempotency and rollback paths.
- Update cost and entitlement documentation to state that modeled estimates are not bills or hard
  spend caps, and that AWS budget alerts are not product entitlement enforcement.
- Add representative pricing and admission contracts. Do not claim live comparison without
  verified AWS billing evidence.

## Acceptance criteria

| Task | Acceptance criterion | Status |
|---|---|---|
| B13 | Representative estimates can be compared to actual AWS charges with a traceable source and matching billing window. | Partial: AWS Budgets actuals are project-tagged and visible beside the estimate, but the mapped project's execution history has no successful apply. A representative applied workload and matching-period reconciliation remain open. |
| B15 | Configured trial/subscription quotas gate expensive operation admission atomically and tenant-safely, including concurrent requests and expiry. | Implementation, PostgreSQL concurrency contracts and full standard CI passed hosted run 52666167134; the new evidence update needs a fresh CI run. |
| BD8 | Estimate scope, uncertainty, exclusions and the separation from AWS alerts/spend enforcement are documented. | Implemented in candidate docs; review and CI pending. |
| Paired frontend | F6/F16 label estimate, actual and forecast distinctly; actual values appear only with supporting billing evidence. | Frontend PR #141 pending. |

## Acceptance status

The code candidate is rebased on current main. B15 and BD8 are implemented and passed hosted CI.
B13 is still partial: a read-only project-budget-to-plan cross-check found no successful applied
execution for the mapped project, so the available charges cannot support a representative
estimate-to-actual claim.

## Tests / validation performed

- No local test suite was run, per the project workflow.
- `git diff --check` and hosted CI are still required for this implementation commit.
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

- Complete the frontend comparison display in PR #141 and run the paired acceptance gates.
- Run the PostgreSQL race/expiry contracts in hosted CI and review any failures before treating B15 as complete.
- If customer-account billing evidence is unavailable, keep B13 explicitly open and report the
  exact source needed rather than substituting fixture data for actual charges.
- Keep organization-scoped subscription-admission records in Release 4 export/deletion scope;
  redact their caller-supplied idempotency keys from exports.
