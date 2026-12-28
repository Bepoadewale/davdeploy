# test838 — feat: container worker and job queue blueprint (apply scope v14, profiles v17 and plan v6)

Date: 2026-12-26

Execution type: real AWS execution, as recorded in the PR's verification report

Customer repository: none (a control-plane change)

Commit: `5d29133753bbcd8662a063b3e583817a8b1d9438` (merge of `feat/container-worker-queue` into `main`)

AWS account: the control-plane account

AWS region: `us-east-1`

This report was written after the merge from PR #838's verification report; the PR is the primary record.

## Resources created

Recorded in the commands below.

## Commands executed

- `pytest -q`: 3028 passed, including `tests/test_container_worker_blueprint.py`.
- `make lint`: passed.
- `pyright`: 0 errors.
- `openapi-check` and `terraform-validate`: passed.
- Local replay (Terraform 1.14.7, AWS provider 6.75.0): policy reviews only; pricing COMPLETE 4892–9257; apply scope `nova-apply-plan-scope.v14` within the STS size limit.

## Observed result

None.

## Teardown

- It also routes containerized apps with jobs to the container profile instead of Lambda. It fixes container queue bounds never reaching pricing, and extends apply access (v14), the apply ceiling (v17), the plan reads (read v1.10, plan role v6) and teardown verification.
- The hosted cycle (template publish, stack updates, deploy, job round trip, teardown) follows the merge.

## Final boundary

- The hosted cycle (template publish, stack updates, deploy, job round trip, teardown) follows the merge.
- PostgreSQL plus a worker is not offered yet.
