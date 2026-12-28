# test884 — One CloudFormation stack connects an AWS account

Date: 2026-12-27

Execution type: real AWS execution, as recorded in the PR's verification report

Customer repository: none (a control-plane change)

Commit: `63e748b25d2466c2629538c88c51c5f637e0ef95` (merge of `feat/one-stack-connect` into `main`)

AWS account: the control-plane account

AWS region: `us-east-1`

This report was written after the merge from PR #884's verification report; the PR is the primary record.

## Resources created

Recorded in the commands below.

## Commands executed

- `aws cloudformation create-stack` (eu-north-1, test connection ID): CREATE_COMPLETE; the discovery, plan, NovaApply, EcsInfrastructure and EksNode roles exist. Deleted afterwards.

## Observed result

- Stack test: `CREATE_COMPLETE` with the roles `davdeployDiscovery-`, `davdeployPlan-`, `davdeployNovaApply-`, `davdeployEcsInfrastructure-` and `davdeployEksNode-nested-test-0001`; then `stack-delete-complete`.

## Teardown

- [x] A test stack in eu-north-1 reached CREATE_COMPLETE with all roles, then deleted cleanly
- `aws cloudformation create-stack` (eu-north-1, test connection ID): CREATE_COMPLETE; the discovery, plan, NovaApply, EcsInfrastructure and EksNode roles exist. Deleted afterwards.
- Stack test: `CREATE_COMPLETE` with the roles `davdeployDiscovery-`, `davdeployPlan-`, `davdeployNovaApply-`, `davdeployEcsInfrastructure-` and `davdeployEksNode-nested-test-0001`; then `stack-delete-complete`.

## Final boundary

- The hosted one-stack verification.
