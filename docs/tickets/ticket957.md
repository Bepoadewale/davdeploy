# ticket957 — Release 3: customer isolation and abuse prevention

PR: #957
Branch: codex/paid-readiness-release-3

## Problem / goal

Complete backend Release 3 tasks B4, B6, BD3, BD4 and BD10 from
[`docs/PAID_CUSTOMER_READINESS.md`](../PAID_CUSTOMER_READINESS.md). Coordinate
with the frontend Release 3 task F14 before calling the release complete.

## Current repo state

- Backend PR #956 (Release 2 private source packaging and compatibility) is
  merged at `fbb65660ce0bf1f67e17bed9bf0221902b5e2d3e`.
- The hosted environment canary and protected Terraform plan passed on that
  commit. The exact-SHA protected control-plane apply is being monitored
  separately; this branch does not change the Terraform root.
- Expensive request protection currently includes a process-local IP guard.
  There was no durable per-organization plan-generation bucket.
- Product services already scope many project, plan-run and execution queries
  by the verified principal's organization. This release strengthens evidence
  for settings/secrets and generated-plan artifact access.

## Research / references used

- [`docs/DEVELOPMENT_WORKFLOW.md`](../DEVELOPMENT_WORKFLOW.md) — CI-first
  validation and hosted run boundaries.
- [`docs/security/TENANT_ISOLATION_EVIDENCE.md`](../security/TENANT_ISOLATION_EVIDENCE.md)
  — tenant boundary evidence and log exposure boundary.
- [`docs/security/ORGANIZATION_RATE_LIMITS.md`](../security/ORGANIZATION_RATE_LIMITS.md)
  — published organization rate policy.
- [`docs/security/CUSTOMER_AWS_ACCESS.md`](../security/CUSTOMER_AWS_ACCESS.md)
  — customer role permissions and update workflow.

## Work planned for the PR

| Task | Acceptance criterion | Status |
|---|---|---|
| B4 | Workspace settings, customer secret operations, saved-plan artifacts, plan runs, execution evidence and concurrent worker claims are covered by tenant-boundary regression evidence. | Implemented; CI rerun pending. |
| B6 | New plan generation, explicit retry and re-plan share a durable organization bucket across API instances; an organization cannot spend another organization's allowance. | Implemented; CI rerun pending. |
| B6 | Policy is five requests per minute with a two-token burst allowance; idempotent replay does not consume a token. | Implemented; CI rerun pending. |
| B6 | A throttle returns HTTP 429, machine-readable error details and `Retry-After` seconds. | Implemented; CI rerun pending. |
| BD3 | Tenant scope and limits of the regression evidence are documented. | Implemented; review pending. |
| BD4 | Customer role boundaries and the supported role-update path are documented. | Implemented; review pending. |
| BD10 | Rate limit scope, refill/burst behavior, persistence and retry guidance are documented. | Implemented; review pending. |
| F14 | Browser explains usage limits and renders the retry time without treating throttling as a deployment failure. | Paired frontend PR pending. |

## Acceptance criteria

Tenant data and artifacts remain organization-scoped, and cross-organization
requests are denied. Expensive plan generation, retry and re-plan use one
durable shared organization bucket with a five-per-minute policy and a
two-token burst. Throttled callers receive HTTP 429 with retry metadata.
Documentation explains the isolation evidence, permissions and limit
behavior. The paired browser renders the throttle as a safe retry condition.

## Acceptance status

Implementation is complete. On head `4e41c2fe`, Python, local end-to-end,
cloud contracts, policy, Terraform security, supply chain and secrets all
passed. The documentation job used the earlier pull-request description and
failed because it lacked a `Relevant logs` subsection; the current description
has that subsection. A fresh full run is required. Hosted deployment and
customer certification remain pending.

## Tests / validation performed

- No local tests were run, following the owner's CI-first instruction.
- The first ready-for-review attempt exposed four Ruff import-order errors;
  the follow-up commit corrected them.
- GitHub Actions run `52613474063` passed policy, Terraform security, cloud
  contracts and supply chain; Python and local end-to-end hit the missing
  numbered-ticket marker. Ticket and evidence conventions are corrected.
- GitHub Actions run `52615298516` passed Python, local end-to-end, cloud
  contracts, policy, Terraform security, supply chain and secrets. Its
  documentation gate used the pre-edit PR description and failed on the
  missing `Relevant logs` subsection; the current PR description has been
  corrected.
- A fresh full CI run is required on the corrected PR description before
  merge.

## Evidence files produced

- Backend evidence file: [`docs/test/test957.md`](../test/test957.md).
- Hosted release and customer certification remain separate gates; no customer
  plan is approved, applied or destroyed by this PR.

## Boundaries

- Organization limits protect expensive plan generation and do not claim to be
  a subscription quota or an AWS spend cap.
- Customer role policies remain fixed, versioned and separate for discovery,
  plan-only access and apply.
- The browser cannot authorize tenants, AWS permissions, approvals or apply.

## Follow-up work

- Complete the paired frontend F14 change, then run the full required CI matrix
  once for the coordinated release candidate.
- After merge, deploy through the protected release flow and verify API
  behavior without applying a customer plan.
- Record any post-release behavior in the relevant hosted evidence record.
