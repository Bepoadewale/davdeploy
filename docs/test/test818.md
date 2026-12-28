# test818 — fix: container teardown reads its tenant from the approved service scope

Date: 2026-12-25

Execution type: real AWS execution, as recorded in the PR's verification report

Customer repository: none (a control-plane change)

Commit: `ef2443c77b14945a424603c9f0731d66c8770ed0` (merge of `fix/container-teardown-suffix` into `main`)

AWS account: the control-plane account

AWS region: `us-east-1`

This report was written after the merge from PR #818's verification report; the PR is the primary record.

## Resources created

Recorded in the commands below.

## Commands executed

- `.venv/bin/python -m pytest -q -p no:cacheprovider`: 2869 passed (new: `test_container_teardown_reads_its_tenant_suffix_from_the_service_scope`).
- `make lint`, `pyright`: pass.

## Observed result

```
DavDeploy exact-plan apply did not complete (approved destroy plan has no tenant-scoped apply session); inspect the durable run.
```

## Teardown

- The hosted container teardown (run 991ea9ec) stopped before Terraform with "approved destroy plan has no tenant-scoped apply session". The apply runner read the tenant suffix only from the data blueprints' bucket ARN, and the container session policy has none. It now also reads the suffix from the container scope's ECS service ARN, and still requires exactly one.
- `.venv/bin/python -m pytest -q -p no:cacheprovider`: 2869 passed (new: `test_container_teardown_reads_its_tenant_suffix_from_the_service_scope`).
- DavDeploy exact-plan apply did not complete (approved destroy plan has no tenant-scoped apply session); inspect the durable run.
- The hosted teardown re-runs after deploy.

## Final boundary

The hosted teardown re-runs after deploy.
