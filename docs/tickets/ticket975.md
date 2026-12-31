# ticket975 — move customer data cleanup grants to a managed API policy

PR: https://github.com/Bepoadewale/davdeploy/pull/975
Branch: `fix/api-customer-data-managed-policy`

## Problem / goal

The protected serverless-control-plane apply failed while updating the `davdeploy-api` inline policy because it exceeded AWS IAM's 10,240-byte aggregate role limit. The API role's existing inline policies are already 10,133 bytes. Move the new customer export, version-cleanup and connection-secret deletion permissions into a dedicated managed policy created by the Terraform operations bootstrap and attached by the control-plane root.

## Current repo state

- Main commit: `7ef8dcdf02075ba25b1241e217b771cd1076deea` (PR #974).
- Control-plane plan run `52875419573` passed and saved a plan with 7 creates, 12 in-place changes, 0 destroys and 0 replacements.
- Protected apply run `52875931024` failed on `iam:PutRolePolicy` for `davdeploy-api` with AWS `LimitExceeded` (10,240-byte limit).
- Read-only IAM inspection measured the current six API inline policies at 10,133 bytes combined. The API role has 7 attached managed policies, below the default 10-policy attachment limit.
- The failed apply partially created the customer export bucket and configured public access blocking, AES256 encryption, versioning, one lifecycle rule and a non-public bucket policy. A fresh protected plan must reconcile this state.
- The same apply was blocked by the API inline-policy limit before updating that policy. No customer workload plan was approved or applied.

## Research / references used

- Protected plan `52875419573` and protected apply `52875931024`.
- Read-only IAM role-policy size and attached-policy count inspection.
- Read-only export-bucket checks after the partial apply.
- `infrastructure/terraform/serverless-control-plane/main.tf`: `aws_iam_role_policy.api`, API policy attachments and conditional Nova state resources.
- `infrastructure/terraform/terraform-operations-bootstrap/main.tf`: managed policies for API grants, plan/release buckets and apply-role capabilities.
- `tests/test_terraform_operations_bootstrap.py`, `tests/test_nova_plan_artifact_infra.py` and `tests/test_serverless_runtime.py`: current infrastructure boundary assertions.

## Work planned for the PR

- Create `davdeploy-api-customer-data-lifecycle` as a dedicated managed policy in the operations-bootstrap root.
- Scope S3 access to the workspace export prefix, customer execution state prefix, Nova plan artifact prefix and Nova Terraform state prefix only.
- Include only the read/write/export and version-list/delete actions required for customer data export/deletion, plus `secretsmanager:DeleteSecret` on `davdeploy/customer-connections/*`.
- Remove those new permissions from the `davdeploy-api` inline policy and add a data-source reference and managed-policy attachment in the serverless-control-plane root.
- Add hosted regression coverage for exact bucket/path scope, required actions, forbidden wildcard/delete scope and attachment; update existing tests that expect these actions inline.
- Run hosted CI. After merge, generate and inspect a fresh operations-bootstrap plan, apply it through the PID run monitor, then run the same-commit read-only canary and a fresh control-plane plan before any apply retry.

## Acceptance criteria

| Criterion | Status |
|---|---|
| New customer lifecycle grants are removed from the near-limit API inline policy. | Implemented; hosted CI pending |
| Managed policy contains only exact customer data paths and secret namespace. | Implemented; hosted CI pending |
| Control-plane root attaches the managed policy to `davdeploy-api`. | Implemented; hosted CI pending |
| Regression tests check policy actions, resource scope and attachment. | Implemented; hosted CI pending |
| All required hosted PR checks pass on final head. | Pending |
| Fresh post-merge plan reconciles the partial apply before retry. | Pending |
| No customer workload plan is approved or applied. | In scope |

## Acceptance status

The apply failure and current 10,133-byte inline-policy size are confirmed. The bucket exists with public access blocked, AES256 encryption, versioning, its lifecycle rule and a non-public policy. The new customer data lifecycle grants now live in a separate managed policy; the customer workload remains unapproved and unapplied. Hosted CI is pending.

## Tests / validation performed

- Read-only AWS IAM inspection: `davdeploy-api` inline policies total 10,133 bytes; 7 managed policies are attached.
- Read-only export bucket inspection confirms the controls listed above are active.
- Hosted run `52875931024` identifies the inline-policy size failure.
- `git diff --check` — passed on implementation commit `f3a78e84`; PR is ready and hosted CI is pending.
- No local test suite will be run for this Nova release work; hosted CI is the validation gate.

## Evidence files produced

- `docs/tickets/ticket975.md`

## Boundaries

- No wildcard S3 resources or secret names.
- Keep version-list and version-delete actions confined to the four owned prefixes.
- Do not reuse the failed saved Terraform plan.
- Do not approve or apply a customer workload plan.

## Follow-up work

After merge, run a fresh operations-bootstrap plan/apply for the managed policy, then a same-commit hosted environment canary and new protected control-plane plan. Inspect actual planned actions after the partial apply before considering a fresh apply.
