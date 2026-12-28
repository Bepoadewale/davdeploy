# test885 — Hide the separate deploy-role link for one-stack connections

Date: 2026-12-27

Execution type: real AWS execution, as recorded in the PR's verification report

Customer repository: none (a control-plane change)

Commit: `553e53959d966acc3be7a2b682de7da977234771` (merge of `fix/one-stack-deploy-role` into `main`)

AWS account: the control-plane account

AWS region: `us-east-1`

This report was written after the merge from PR #885's verification report; the PR is the primary record.

## Resources created

Recorded in the commands below.

## Commands executed

- Hosted check of #884 (connection 7acefc7b): one stack reached CREATE_COMPLETE, and one verify returned SUCCEEDED.

## Observed result

- `{'setup_state': 'VERIFIED', 'plan_role_setup_state': 'PROFILE_VERIFIED', 'apply_role_setup_available': True}`: the last value is what this PR fixes.

## Teardown

No teardown recorded in the PR.

## Final boundary

- Hosted recheck after deploy.
