# test958 — backend Release 4

Date: 2026-12-29
Execution type: GitHub Actions CI plus read-only AWS preflight; no local test suite
Customer repository: none
Commit: 98ce2ae8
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
- Draft contract run `52631937114` passed on `dfa70f67`, including 1,432 targeted Nova and artifact
  contract tests, lint, representative blueprint validation and OpenAPI contract check. It did not
  run the full Python suite; regular CI matrix jobs remain skipped while the PR is a draft.
- Run `52632228614` caught Ruff import ordering in the new inventory contract test. The import was
  corrected before the next candidate.
- Preceding run `52628950399` found one import-order lint issue in the new contract test; it was
  fixed before the passing run.
- `bash -n scripts/control-plane-aurora-restore-drill.sh` and `git diff --check` passed.
- The script's read-only AWS preflight passed for the active Aurora Serverless v2 control-plane
  cluster. It confirmed encryption, private database instances, Data API and managed secret
  configuration and an available latest-restorable time. It did not execute SQL, create a snapshot,
  create a restore target, or write data.
- No local tests were run, following the owner's CI-first instruction.
- Run `52633528572` exposed two inventory-contract boundary mistakes: prose was parsed as a table
  name, then the organization root row was omitted. Both are fixed in the current test.
- Draft contract run `52634312216` passed on `a3c9488b`, including the 1,432 Nova/artifact tests,
  lint, blueprint validation, OpenAPI, and the Release 4 inventory, restore-script and operational
  surface contracts.
- Export implementation run `52639957106` found Ruff import ordering and an obsolete noqa comment;
  both were corrected. Run `52640430776` then found one remaining Ruff import-order issue in the
  focused export test, corrected on the current branch. The current candidate requires a fresh run.
- Run `52641101145` passed the 1,432 contract set, Release 4 tests, workspace export integration,
  Terraform validation, blueprint validation, and OpenAPI checks. Its complexity ratchet correctly
  rejected the new 21-branch export builder; that logic has since been split into bounded helpers.
  A fresh candidate run is required.
- Draft contract run `52641768060` passed the export tests, Terraform validation, complexity ratchet,
  and full targeted contract steps on commit `3bf2d0e0`. The current follow-up adds free-text secret
  redaction cases and strict rejection of the S3 `null` version ID; it needs a fresh CI run.
- Draft contract run `52642376818` passed on commit `3e61f239`: targeted Nova/artifact and Release 4
  tests, workspace export service integration, Terraform validation, blueprint validation, Ruff,
  complexity ratchet, and OpenAPI contract check.
- Draft contract run `52673551272` passed on candidate `ee6705eb`. It covered the Nova/artifact
  contract suite, Release 4 operational contracts, workspace export/deletion integration, control-
  plane Terraform validation, blueprint validation, lint/complexity, and OpenAPI. This is targeted
  hosted validation, not the full CI matrix.
- No customer-managed AWS account, customer repository, hosted data request, restore target, or
  deployment was accessed. The owner's AWS account was used only for read-only preflight.

## Observed result

- The targeted Nova draft-contract gate is green, including customer export path and Terraform
  validation. This is not the full CI matrix; regular CI remains skipped while the PR is a draft.
- The code changes expose only validated teardown details and replace a false immediate `READY`
  export response with a durable `REQUESTED` state. The current candidate also adds a confirmed
  deletion worker for database rows, tenant-validated S3 versions and managed Secrets Manager
  references; its hosted candidate gate is pending.

## Teardown

No resources were created; no cleanup was needed.

## Final boundary

- This CI run does not certify Release 4 or customer workloads.
- Database restore, real export/deletion processing, remote access revocation, and hosted survivor
  rendering remain unverified.
- A request in `REQUESTED` state is not evidence that data was exported or deleted.
- The Aurora-specific restore runbook now records the active cluster shape, measured-evidence
  contract, latest-restorable-time RPO basis and exact temporary resource names. No billable restore
  drill has been run.
- `customer-data-inventory.md` enumerates tenant-owned database tables, external storage and
  offboarding dependencies. Backend CI checks that its table list matches the ORM metadata; live
  verification of export and deletion processing remains open.
