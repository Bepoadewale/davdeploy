# test831 — feat: container + PostgreSQL blueprint (container-postgres-v1)

Date: 2026-12-26

Execution type: real AWS execution, as recorded in the PR's verification report

Customer repository: none (a control-plane change)

Commit: `3bda9259efc53c5fb4bf5e9a647da57edd3d2055` (merge of `feat/container-postgres-blueprint` into `main`)

AWS account: the control-plane account

AWS region: `us-east-1`

This report was written after the merge from PR #831's verification report; the PR is the primary record.

## Resources created

Recorded in the commands below.

## Commands executed

- `pytest -q`: 2995 passed.
- `make lint`: passed (complexity ratchet held).
- `pyright`: 0 errors.
- `make openapi-check`: snapshot matches.
- `scripts/terraform-validate.sh`: valid.
- `aws cloudformation validate-template` (re-rendered customer template): valid, CAPABILITY_NAMED_IAM.
- Local plan replay through `GeneratedTerraformPlanRunner` (Terraform 1.14.7, AWS provider 6.75.0): 19 creates; policy reviews only; pricing COMPLETE (3666–24405 minor units); apply access `nova-apply-plan-scope.v13`, 1,648 bytes, 30 simulation probes.

## Observed result

The first replay refused, in order:
- `credential and secret fields must use a typed secret_reference`;
- `container_inventory_unsupported`;
- `policy_critical_value_unknown` on the service and the cluster;
- `aurora_configuration_unpriced`;
- `ecs_express_usage_assumptions_missing`;
- apply access UNAVAILABLE.

After the fixes in this PR, the replay was clean.

## Teardown

- The hosted deploy, update and teardown have not run yet. They follow the deploy and the customer stack update to role profile v15.

## Final boundary

- The hosted deploy, update and teardown have not run yet. They follow the deploy and the customer stack update to role profile v15.
- The task execution role's secret read is not yet exercised live.
