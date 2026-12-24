# ticket754: allow HTTP API stage tagging and the DynamoDB managed key in Nova apply (scope v6, role profile v5)

PR: https://github.com/Bepoadewale/davdeploy/pull/754
Branch: `fix/apply-scope-stage-tags-and-dynamodb-key`

## Problem / goal

Hosted apply run 548f49ea (scope v5) got past the service-linked-role check, then still failed:

- `apigateway CreateStage AccessDenied`. I reproduced it with a temporary probe role holding the same ceiling (since deleted): `not authorized to perform: apigateway:TagResource on resource: …/apis/jhba8unk3k/stages`. Tagging on create authorizes `apigateway:TagResource`, which the ceiling did not grant. Without tags the same call succeeded.
- `dynamodb CreateTable AccessDenied` after `kms DescribeKey AccessDenied … with an explicit deny` (invoked by `dynamodb.amazonaws.com`). Plan policy requires `server_side_encryption.enabled = true`, which uses the AWS-managed `aws/dynamodb` key, and DynamoDB calls KMS as the caller.

## Current repo state

- `main` at `0b84e34` (after #753).

## Research / references used

- CloudTrail for session `davdeploy-nova-apply-548f49ea…`.
- The probe-role reproduction.
- `kms list-aliases`: key 6e276361 is `alias/aws/dynamodb`.

## Work planned for the PR

- **Role ceiling, profile v5:** add `apigateway:TagResource` and `apigateway:UntagResource`. Add `kms:CreateGrant` and `kms:DescribeKey` on `*`, only with `kms:ViaService` like `dynamodb.*.amazonaws.com`. No other KMS action is allowed: the ceiling deny still blocks Decrypt, key-policy and deletion actions. The template is re-rendered.
- **Session scope, v6:** add the two key actions to the `"*"` statement; the ceiling supplies the via-DynamoDB condition. Key ARNs are in-account and regional, so the regional deny already confines them. Fold the single-bucket `s3:*` allow into the named-resource statement (each service's actions match only its own ARNs). The size is now 1,987 bytes in us-east-1 and 2,042 in ap-southeast-2.
- **Verifier:** probe the key actions on `"*"` with `kms:ViaService = dynamodb.<scope region>.amazonaws.com`, and probe the tag actions separately on `/apis/<probe>/stages`, since the IAM simulator refuses to mix them with the HTTP verbs.
- Retain the previous template key `3800f4f9….yaml` for the template host.

## Acceptance criteria

- [x] Tests pin the ceiling's tag actions and its exact key statement, the deny exclusions, the `"*"` probe set and context, and the separate stage-tag probe. Size is checked in two regions.
- [ ] PR-head CI passes.
- [ ] Template `120fae085b9275e313bac3f38d236e11ef63430ce7953e26caa1418233cf05ab` published, customer stack updated, and the live role verified against v6.
- [ ] Hosted apply completes.

## Acceptance status

- Met locally.

## Tests / validation performed

- `pytest -q` (2,646 passed), `make lint`, `pyright` and `terraform-validate.sh`.

## Evidence files produced

- `docs/tickets/ticket754.md`

## Boundaries

- The key grant is limited to calls DynamoDB makes, and to describing and creating grants on keys. No direct encrypt or decrypt is allowed, and no key administration.

## Follow-up work

- Health and teardown (gates 5 and 6) rebase as scope v7 and profile v6.
