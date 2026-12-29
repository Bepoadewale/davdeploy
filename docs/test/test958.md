# test958 — backend Release 4

Date: 2026-12-29
Execution type: GitHub Actions CI only; no local test suite
Customer AWS resources: none accessed
Hosted customer data: none accessed

## Changes under CI

- Tenant-scoped listing and truthful `REQUESTED` status for workspace data lifecycle requests.
- Validated teardown survivor evidence exposed in customer-safe apply-run summaries.
- API integration and operations documentation for data request limits and completion evidence.

## Commands and outcomes

- Backend CI: pending on PR #958.
- No local tests were run, following the owner’s CI-first instruction.
- No restore drill, data export, data deletion, customer-account action, or AWS mutation was run.

## Unverified behavior and open Release 4 work

- Control-plane database restore timing and integrity remain unverified; the runbook requires an
  isolated, cost-bearing restore target and an explicit decision on cleanup.
- The API records and lists export/deletion requests but does not produce a download or perform
  deletion. An operator queue and verified processing path remain required.
- Customer cloud/source-control credential revocation and recovery from a live interrupted build
  still require release evidence.
- Hosted teardown survivor rendering has not yet been exercised against a hosted customer test
  workspace.

## Boundaries

This evidence does not certify Release 4 or any customer workload lifecycle. Requests in
`REQUESTED` state are pending, not completed.
