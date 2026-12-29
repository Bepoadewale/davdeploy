# test958 — backend Release 4

Date: 2026-12-29
Execution type: GitHub Actions CI plus read-only AWS preflight; no local test suite
Customer repository: none
Commit: pending Release 4 update
AWS account: read-only profile used; identifier omitted
AWS region: us-east-1

## Resources created

No AWS or customer resources were created by these code and documentation changes.

## Commands executed

- Backend GitHub Actions run `52623439157` failed in `Check API contract` because the checked-in
  snapshot did not exactly match the generated OpenAPI response shape for the new GET operation.
- The snapshot correction is committed in `2f13db64`; a fresh CI run is pending.
- Draft contract run `52624769420` passed `nova-contracts` after the snapshot correction. The
  regular CI matrix remained skipped because PR #958 was still a draft.
- Draft contract run `52626102166` passed `nova-contracts` on `e24d0ea3`. The full Python,
  policy, cloud-contract and documentation jobs remain skipped while the PR is a draft.
- `bash -n scripts/control-plane-aurora-restore-drill.sh` and `git diff --check` passed.
- The script's read-only AWS preflight passed for the active Aurora Serverless v2 control-plane
  cluster. It confirmed encryption, private database instances, Data API and managed secret
  configuration. It did not execute SQL, create a snapshot, create a restore target, or write data.
- No local tests were run, following the owner's CI-first instruction.
- No customer account, customer repository, hosted data request, restore target, or deployment was
  accessed.

## Observed result

- CI failure is isolated to the OpenAPI contract snapshot. No implementation test result is claimed
  yet.
- The code changes expose only validated teardown details and replace a false immediate `READY`
  export response with a durable `REQUESTED` state.

## Teardown

No resources were created; no cleanup was needed.

## Final boundary

- This CI run does not certify Release 4 or customer workloads.
- Database restore, real export/deletion processing, remote access revocation, and hosted survivor
  rendering remain unverified.
- A request in `REQUESTED` state is not evidence that data was exported or deleted.
- The Aurora-specific restore runbook now records the active cluster shape, measured-evidence
  contract and exact temporary resource names. No billable restore drill has been run.
