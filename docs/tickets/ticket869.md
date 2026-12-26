# ticket869: Let EC2 encrypt a VM's root volume with the managed EBS key

PR: #869
Branch: fix/vm-ebs-key

## Problem / goal

With #868 deployed, the hosted VM launch was authorized (i-039067c25731a3147
started at 16:54:54), but the instance terminated at once with
`Client.InvalidKMSKey.InvalidState`. EC2 encrypts the root volume with the
AWS managed `aws/ebs` key as the caller. CloudTrail shows
`kms:GenerateDataKeyWithoutPlaintext` refused by an explicit deny in an
identity policy: the inline ceiling's guard `Deny NotAction` did not list it,
and nothing allowed the key's use.

## Current repo state

The inline ceiling allowed KMS only for DynamoDB, ACM, Lambda and RDS keys.
The VM ceiling, session and preflight had no KMS at all.

## Research / references used

- CloudTrail `GenerateDataKeyWithoutPlaintext` 16:54:55 on
  `key/aa0f5cd6-...`, the key described as "Default key that protects my EBS
  volumes".
- IAM simulator, live ceiling: an explicit deny at the inline guard for
  `GenerateDataKeyWithoutPlaintext` and `ReEncryptFrom`, and implicit denials
  for the rest.

## Work planned for the PR

- The VM managed policy allows `CreateGrant`, `Decrypt`, `DescribeKey`,
  `GenerateDataKeyWithoutPlaintext` and `ReEncryptFrom/To`, only through
  `ec2.*.amazonaws.com` and only on `alias/aws/ebs`.
- The inline guard exempts `kms:GenerateDataKey*` (replacing the exact
  `kms:GenerateDataKey`) and `kms:ReEncrypt*`, adding 18 bytes for 10,190 of
  10,240 in total.
- The VM session allows those KMS actions in the account and region, at 2016
  of 2048 bytes.
- Preflight probes the EBS key through EC2.
- Role profile v28, scope v21. Key 9de2488b is retained.

## Acceptance criteria

- The simulator allows every VM probe, including the EBS key, under the new
  ceiling and session. The live ceiling fails the new probe. The key stays
  refused through any other service.

## Acceptance status

Met locally (new 0 denials, live 6 on the key, `implicitDeny` via S3).

## Tests / validation performed

- `pytest` (3181 passed), with a regression test.
- `make lint`.

## Evidence files produced

The re-rendered `infrastructure/cloudformation/customer-nova-apply-role.yaml`.

## Boundaries

- Only the AWS managed EBS key, only through EC2.

## Follow-up work

- Publish the template and re-apply the VM.
