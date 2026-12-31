# ticket974 — move export bucket permission to a managed policy

PR: https://github.com/Bepoadewale/davdeploy/pull/974
Branch: `fix/terraform-apply-export-bucket-managed-policy`

## Problem / goal

PR #973 added exact-bucket setup permissions to the Terraform apply role's inline policy. The first reviewed bootstrap apply failed because that inline policy exceeded AWS IAM's 10,240-byte role limit. Keep the same narrow permission in a dedicated managed policy and attach it to the existing GitHub Terraform apply role.

## Current repo state

- Main commit: `2d08daf59d4699e40a91d360a0d59f7b203e7df0` (PR #973).
- The protected control-plane apply `52858368705` stopped at `s3:CreateBucket` for the named customer export bucket.
- PR #973's local bootstrap plan contained one in-place update to `aws_iam_role_policy.apply_backend`. The monitored apply `paidreadiness-exportbucket-permission-20261231` failed with IAM `PutRolePolicy` `LimitExceeded` before changing AWS.
- Read-only inspection of the live inline policy confirms it still has its original ten statements and no export-bucket grant.
- The local bootstrap plan is not reusable after this PR; regenerate and review a fresh plan after merge.

## Research / references used

- Terraform apply failure log: `/var/folders/p1/wtz8hss162jgrh2bgrn3fwn40000gn/T/davdeploy-terraform-runs/paidreadiness-exportbucket-permission-20261231.log`.
- Read-only IAM policy inspection of `davdeploy-terraform-apply-backend`.
- `infrastructure/terraform/terraform-operations-bootstrap/main.tf`: current inline policy and the existing managed `apply_runtime_config` permission.
- `infrastructure/terraform/serverless-control-plane/customer_data_exports.tf`: required actions on the exact bucket.
- AWS IAM role inline policy limit: 10,240 bytes, as returned by IAM during the failed apply.

## Work planned for the PR

- Remove the new export bucket statement from the large inline backend policy.
- Add a dedicated managed policy with the same exact bucket ARN, region condition, and setup-only actions; exclude delete and object access.
- Attach the managed policy to `davdeploy-terraform-apply-github`.
- Extend bootstrap policy regression coverage to validate the managed policy scope and attachment.
- Run hosted CI. After merge, create and review a fresh operations-bootstrap plan, apply it through the PID run monitor, then run a fresh control-plane canary and plan after reconciling the earlier partial apply.

## Acceptance criteria

| Criterion | Status |
|---|---|
| Export bucket setup permissions are in a dedicated managed policy. | Implemented; cloud-contract validation passed in run `52871419926` |
| Managed policy is attached to the existing Terraform apply role. | Implemented; cloud-contract validation passed in run `52871419926` |
| Permissions remain exact-bucket scoped and exclude deletion/object access. | Implemented; Python regression passed in run `52871419926` |
| Regression coverage validates policy contents and attachment. | Implemented; Python regression passed in run `52871419926` |
| All required hosted PR checks pass on final implementation head. | Passed: run `52871419926`, commit `0450b8f7` |
| Fresh post-merge plan is reviewed before a new apply. | Pending |
| No customer workload plan is approved or applied. | In scope |

## Acceptance status

AWS confirms the inline-policy size ceiling is the immediate blocker. The failed permission update did not alter the live role policy. The export-bucket grant is now in a dedicated managed policy, preserving the exact S3 scope and avoiding any customer permissions change. Hosted CI passed all eight jobs on implementation head `0450b8f7`.

## Tests / validation performed

- Read-only AWS IAM inspection confirmed no export-bucket statement was applied to the inline policy.
- The monitored apply record `paidreadiness-exportbucket-permission-20261231` records the `LimitExceeded` failure and its log path.
- `git diff --check` — passed on implementation commit `5f12a3cb`.
- Hosted CI run `52871419926` passed all eight jobs on implementation commit `0450b8f7`.
- No local test suite will be run; hosted CI is the validation gate for this Nova work.

## Evidence files produced

- `docs/tickets/ticket974.md`

## Boundaries

- Do not grant wildcard bucket access, bucket deletion or object access.
- Do not reuse the failed operations-bootstrap or control-plane saved plan.
- Do not approve or apply a customer workload plan.

## Follow-up work

After merge, produce a new operations-bootstrap plan and confirm it only creates/attaches the managed permission. Then apply the reviewed bootstrap plan, run the same-commit canary, and create a new serverless-control-plane plan that accounts for the earlier partial apply.
