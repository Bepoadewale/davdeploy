# ticket961 — Release 8: paid pilot operations

PR: #961
Branch: `codex/paid-readiness-release-8`

## Problem / goal

Complete backend Release 8 tasks B14 and B16 from
[`docs/PAID_CUSTOMER_READINESS.md`](../PAID_CUSTOMER_READINESS.md), coordinated with frontend
tasks F13 and FD14. Measure pilot milestones using aggregate-only reporting and make support
requests easy to correlate with a verified deployment run.

## Current repo state

- Workspace onboarding, cloud execution state and support tickets are already recorded in the
  control-plane database, but no privacy-conscious pilot outcome report summarizes them.
- Support tickets are tenant-scoped but cannot carry a validated deployment-run reference.
- No current hosted end-to-end paid-pilot walkthrough is evidenced by this PR bootstrap.

## Research / references used

- [`docs/PAID_CUSTOMER_READINESS.md`](../PAID_CUSTOMER_READINESS.md) — canonical task register.
- [`docs/architecture/hosted-persistence.md`](../architecture/hosted-persistence.md) — persistence boundary.
- [`docs/architecture/customer-pilot-outcomes.md`](../architecture/customer-pilot-outcomes.md) — reporting definitions and support-reference rules.
- Existing `AuditEvent`, `CloudExecutionRun` and `SupportTicket` records — report sources.

## Work planned for the PR

- Add a repeatable reporting command that returns only aggregate onboarding, healthy deployment,
  repeat-use and support counts over a bounded time window.
- Accept an optional deployment reference on a support request; validate type, identifier and
  organization ownership before recording it in the support body and audit event.
- Keep the frontend support workflow paired with a contextual run link and a walkthrough that
  distinguishes the operator procedure from actual live acceptance evidence.

## Acceptance criteria

| Task | Acceptance criterion | Status |
|---|---|---|
| B14 | The reporting command measures onboarding, first healthy deployment, repeat use and support load without emitting customer identifiers or content. | Implemented; hosted checks pending. |
| B16 | Support requests can include only a verified run reference from the authenticated workspace. | Implemented; hosted checks pending. |

## Acceptance status

Aggregate reporting and tenant-checked support references are in the candidate. Hosted CI is
pending. A real end-to-end customer walkthrough remains a paired frontend/live-evidence gate.

## Tests / validation performed

- No local test suite was run; hosted GitHub Actions is required.
- Added aggregate outcome and cross-workspace support-reference contracts.

## Evidence files produced

- [`docs/test/test961.md`](../test/test961.md) records hosted check results.

## Boundaries

- The outcome report contains counts only and adds no third-party analytics service.
- No customer AWS resources, billing settings, repository content or credentials are accessed or changed by this PR.
- A walkthrough document does not count as live deployment evidence.

## Follow-up work

- Attach a current hosted deployment and verified teardown record before claiming the paid pilot journey is certified.
