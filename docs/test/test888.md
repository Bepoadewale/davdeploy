# test888 — Allow the Nova health session name in the broker policy

Date: 2026-12-27

Execution type: real AWS execution, as recorded in the PR's verification report

Customer repository: none (a control-plane change)

Commit: `79bb83b9c5a9f99985faec6dbfaed5676c2fb146` (merge of `fix/broker-health-session-name` into `main`)

AWS account: `381491967415`

AWS region: `us-east-1`

This report was written after the merge from PR #888's verification report; the PR is the primary record.

## Resources created

Recorded in the commands below.

## Commands executed

- Live `control-plane-access` policy: `"sts:RoleSessionName": ["davdeploy-apply-verify-*", "davdeploy-nova-apply-*"]`.

## Observed result

- `nova apply credentials refused: run=7f3f278f-7c92-4f90-8589-bd8b9c1963cf purpose=health stage=assume-role error=ClientError aws_code=AccessDenied`

## Teardown

No teardown recorded in the PR.

## Final boundary

- The hosted rerun.
