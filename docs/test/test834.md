# test834 — fix: let container applies authorize security group rules on tagged groups

Date: 2026-12-26

Execution type: real AWS execution, as recorded in the PR's verification report

Customer repository: none (a control-plane change)

Commit: `e64df2e30ee886e54013f548f8fae2fa8b54d3ef` (merge of `fix/container-database-ingress` into `main`)

AWS account: the control-plane account

AWS region: `us-east-1`

This report was written after the merge from PR #834's verification report; the PR is the primary record.

## Resources created

Recorded in the commands below.

## Commands executed

- `pytest -q`: 2996 passed.
- `make lint`: passed.
- `pyright`: 0 errors.
- `aws cloudformation validate-template` on the re-rendered template: valid.

## Observed result

Apply build `davdeploy-nova-saved-plan-apply:6ce4b7cb-22b0-466f-8f68-104f4c28f648`: `DavDeploy terraform failure: EC2 AuthorizeSecurityGroupIngress 403 UnauthorizedOperation`.

## Teardown

No teardown recorded in the PR.

## Final boundary

The retried hosted apply follows the v16 stack update.
