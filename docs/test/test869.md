# test869 — fix(nova): let EC2 encrypt a VM's root volume with the managed EBS key

Date: 2026-12-26

Execution type: real AWS execution, as recorded in the PR's verification report

Customer repository: none (a control-plane change)

Commit: `91be4e069317dbdc84f8e790d6748d1a3d69f4e6` (merge of `fix/vm-ebs-key` into `main`)

AWS account: the control-plane account

AWS region: `us-east-1`

This report was written after the merge from PR #869's verification report; the PR is the primary record.

## Resources created

Recorded in the commands below.

## Commands executed

- `.venv/bin/python -m pytest -q`: 3181 passed. `make lint` is clean.
- Simulator: `new 0 []`, `live 6 [kms:CreateGrant … kms:ReEncryptTo on key/…]`, `via s3: implicitDeny`.

## Observed result

- `aws ec2 describe-instances i-039067c25731a3147`: StateReason `Client.InvalidKMSKey.InvalidState`.
- CloudTrail 16:54:55: `not authorized to perform: kms:GenerateDataKeyWithoutPlaintext on resource: …key/aa0f5cd6-… with an explicit deny in an identity-based policy`.

## Teardown

No teardown recorded in the PR.

## Final boundary

- The hosted re-apply follows publish.
