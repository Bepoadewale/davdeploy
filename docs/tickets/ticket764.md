# ticket764: plan role reads for refreshing existing resources (plan read v1.5, plan role profile v2)

PR: https://github.com/Bepoadewale/davdeploy/pull/764
Branch: `fix/plan-refresh-reads`

## Problem / goal

The first hosted plan made after resources existed failed with `TERRAFORM_PLAN_REJECTED`. The state had 15 resources from the previous partial apply, so Terraform refreshed them. CloudTrail for the plan session shows `logs:DescribeLogGroups` and `kms:DescribeKey` (on `alias/aws/dynamodb`) explicitly denied by the session policy. The plan profile had never been exercised against existing resources.

A probe showed that once the function exists, a third gap follows. If `kms:Decrypt` is denied, `GetFunction` succeeds but drops the environment variables (`Error: AccessDeniedException`), so every plan would show false drift.

## Current repo state

- `main` after #763.

## Research / references used

- CloudTrail for session `davdeploy-nova-plan-f7cfa382…`.
- Probe roles in account 654654474502 (all deleted).

## Work planned for the PR

- **Plan role profile v2** (customer template `customer-discovery-role.yaml`, plan-only role):
  - Allows `kms:DescribeKey`, `logs:DescribeLogGroups` and `logs:ListTagsForResource`.
  - Allows `kms:Decrypt` only via `lambda.*.amazonaws.com` on `alias/aws/lambda`, plus an explicit **Deny on any `kms:Decrypt` not made through Lambda**, so a key-policy grant cannot widen it.
  - The verifier checks both statements exactly.
- **Plan read v1.5** (session): the refresh reads are added only for proposals that contain those types, on `key/*` and `log-group:*` in the trusted account and region.
- **Size fitting:** when over 2,048 bytes, the allow stops repeating the ARNs, and finally collapses to a single allow-all. Both steps have the same effect, because the session's `NotAction` deny lists exactly the allowed reads and its resource and region denies still apply. The DynamoDB blueprint is 1,635 bytes.
- The previous template `8c5d1c…` is retained.

## Acceptance criteria

- [x] Probe (new role policy plus the v1.5 session for the real tenant): GetFunction returns its environment; DescribeLogGroups, log tags, DescribeKey and DescribeTable all succeed. GetFunction on another function, UpdateFunctionConfiguration, and direct Decrypt of real ciphertext are all denied, the last with and without the session.
- [x] Tests: the template validates against the verifier, mutations to the decrypt statements are rejected, and refresh reads stay in the account and region.
- [ ] PR-head CI passes.
- [ ] Template `067561b0f2ab8c09b3a4f696392b1657775497e67d31ed3d28f1980503638576` published, the plan stack updated, and the hosted plan succeeds.

## Acceptance status

- Met locally and in the probe.

## Tests / validation performed

- `pytest -q` (2,683 passed), `make lint`, `pyright` and `terraform-validate.sh`.

## Evidence files produced

- `docs/tickets/ticket764.md`

## Boundaries

- Read-only additions. No object, secret or item contents; decrypt is limited to Lambda function environments the session can already read.

## Follow-up work

- Record a plan-role observed-calls contract from a successful refresh plan.
