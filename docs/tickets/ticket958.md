# ticket958 — Release 4: recovery, monitoring and offboarding

PR: #958
Branch: codex/paid-readiness-release-4

## Problem / goal

Complete backend Release 4 tasks B8–B12 and BD5, BD6, BD9 from
[`docs/PAID_CUSTOMER_READINESS.md`](../PAID_CUSTOMER_READINESS.md). Coordinate with frontend F10
and F15 in paired PR #139 before calling the release complete.

## Current repo state

- Apply-run recovery, alarms and incident endpoints exist, but live recovery evidence and customer
  offboarding are not yet certified.
- Export requests were incorrectly returned as `READY` with only audit evidence, and customers had
  no durable request-history endpoint.
- The worker validates teardown survivors and snapshot outcomes, but customer run summaries did
  not include the individual validated survivors.
- The restore runbook requires an isolated, cost-bearing target; no restore drill has been run for
  this release.

## Research / references used

- [`docs/PAID_CUSTOMER_READINESS.md`](../PAID_CUSTOMER_READINESS.md) — Release 4 acceptance.
- [`docs/OPERATIONS_READINESS.md`](../OPERATIONS_READINESS.md) — control-plane recovery boundary.
- The restore procedure uses Aurora's latest restorable point in time so RPO records the actual
  lag at drill start rather than the age of a daily snapshot.
- [`docs/architecture/customer-aws-connection.md`](../architecture/customer-aws-connection.md) —
  customer-owned AWS role stack lifecycle.
- [`docs/customer-data-lifecycle.md`](../customer-data-lifecycle.md) — request status and limits.
- [`docs/customer-data-inventory.md`](../customer-data-inventory.md) — tenant data and processing scope.
- [`apps/api/src/davdeploy/nova_apply_dispatch.py`](../../apps/api/src/davdeploy/nova_apply_dispatch.py)
  — validated teardown outcome shape.

## Work planned for the PR

- Expose only validated teardown survivor/retained/discarded records in customer-safe run history.
- Replace false `READY` export status with durable `REQUESTED` status and add tenant-scoped request
  history.
- Document recovery, data-lifecycle and offboarding boundaries truthfully.
- Continue the remaining Release 4 items in this candidate and record any external decision needed
  for cost-bearing recovery evidence.

## Acceptance criteria

| Task | Acceptance criterion | Status |
|---|---|---|
| B8 | Interrupted or partial operations recover or report safely without duplicate execution. | Existing code; hosted recovery evidence pending. |
| B9 | Isolated control-plane restore has integrity checks and measured RTO/RPO. | Aurora Serverless v2 drill script and guards are implemented; live restore and exact-target cleanup remain pending. |
| B10 | Export and deletion requests have durable, auditable status and truthful completion semantics. | Request/history and CI-checked tenant data inventory documented; export/delete processor still open. |
| B11 | Customer AWS and GitHub access removal has a supported, verifiable offboarding path. | Product/operator procedure in progress; live verification pending. |
| B12 | Operators can correlate actionable alarms and incidents without exposing customer secrets. | UUID request IDs and redacted failure logs implemented; CI and hosted alarm evidence pending. |
| BD5/BD6/BD9 | Recovery, data lifecycle and offboarding docs match actual behavior. | Updated for the current Aurora control-plane shape and request/offboarding boundaries; final evidence review pending. |

## Acceptance status

Partial implementation is under CI. Release 4 is not complete: the billable restore drill, real
export/delete processing, full access revocation evidence, and live incident/recovery evidence
remain open.

## Tests / validation performed

- Backend draft-contract run `52629545870` passed on `98ce2ae8`, including the checked Python suite,
  lint/complexity gate, representative Terraform blueprint validation and OpenAPI contract check.
- A preceding run `52628950399` found an import-order issue in the new restore-drill contract test;
  Ruff fixed it before the passing run.
- `bash -n scripts/control-plane-aurora-restore-drill.sh` and `git diff --check` passed.
- The read-only AWS preflight passed for the current Aurora Serverless v2 control-plane cluster.
- No local test suite was run, following the owner's CI-first instruction.
- Full regular CI and hosted recovery/data-lifecycle checks remain pending.
- No hosted customer data, customer AWS account, or customer deployment was accessed.

## Evidence files produced

- [`docs/test/test958.md`](../test/test958.md) — CI and hosted execution boundary.
- Hosted restore and recovery evidence is not yet available.

## Boundaries

- No customer workload plan is approved, applied or destroyed by this PR.
- `REQUESTED` means pending. It does not mean data was exported or deleted.
- Do not claim a restore drill or customer-role removal until verified in its owning account.
- Do not create or remove a cost-bearing recovery target without the required exact-target decision.

## Follow-up work

- Complete B8–B12 and BD5/BD6/BD9 within the coordinated Release 4 candidate.
- Merge paired frontend PR #139 only after backend contract and CI pass.
- Record hosted acceptance after deployment, then continue the eight-release readiness sequence.
