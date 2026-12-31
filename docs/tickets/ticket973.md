# ticket973 — grant the Terraform apply role scoped export bucket setup

PR: https://github.com/Bepoadewale/davdeploy/pull/973
Branch: `fix/terraform-apply-export-bucket-permissions`

## Problem / goal

The first protected apply of the merged paid-readiness releases failed before the control-plane rollout completed. AWS denied `s3:CreateBucket` for the exact customer data export bucket. Add a narrow permission to the existing GitHub Terraform apply role so it can create and configure that named control-plane bucket, without bucket deletion or object access.

## Current repo state

- Main commit: `1d53d7092af55f070691528b6223fa6965fa7117` (Release 4 runtime settings fix, PR #972).
- Protected plan `52857519352` passed on that commit after same-commit canary `52857179188`. It proposed 7 export-bucket resources and 12 updates, with zero destroys or replacements.
- Protected apply `52858368705` failed with AWS `AccessDenied` for `s3:CreateBucket` on `davdeploy-customer-exports-<account>-us-east-1`.
- The apply job had been waiting for the configured `terraform-apply` environment reviewer. The owner-approved deployment was then released; Terraform failed in 42 seconds. No customer workload plan was applied.
- The failed apply partially updated two Nova runner IAM policies, two CodeBuild projects, and four Lambda functions before stopping at bucket creation. Terraform state therefore needs reconciliation through a fresh protected plan; never reuse the failed saved plan.

## Research / references used

- Failed protected apply run `52858368705`, failure: missing identity-based `s3:CreateBucket` permission on the export bucket ARN.
- `infrastructure/terraform/terraform-operations-bootstrap/main.tf`: `aws_iam_role.apply` and the existing narrowly scoped S3 provisioning statements.
- `infrastructure/terraform/serverless-control-plane/customer_data_exports.tf`: exact bucket name and required public-access block, ownership, encryption, versioning, lifecycle and bucket policy resources.
- `tests/test_terraform_operations_bootstrap.py`: existing source-level boundary checks for apply-role S3 permissions.

## Work planned for the PR

- Add an apply-role statement scoped to `davdeploy-customer-exports-${account_id}-${region}`.
- Allow only bucket creation and required tags, security configuration, lifecycle, versioning and policy configuration, with the existing region location condition.
- Explicitly exclude bucket deletion and object access.
- Add regression checks for the exact bucket scope and permission boundary.
- Run the hosted PR checks; after merge, perform read-only canary, one fresh protected plan on the merged SHA, and review it before any apply retry.

## Acceptance criteria

| Criterion | Status |
|---|---|
| Apply role can create and configure only the named customer export bucket. | Implemented; cloud-contracts CI passed in run `52866563880` |
| Permission does not include bucket deletion or object access. | Implemented; Python regression passed in run `52866563880` |
| Regression coverage checks resource scope and forbidden actions. | Implemented; Python regression passed in run `52866563880` |
| Required hosted PR checks pass on final implementation head. | Passed: run `52866563880`, commit `ad33b347da9d4fe513970c4dcedb9622938d0416` |
| Fresh post-merge protected plan succeeds and is fully reviewed before any apply retry. | Pending |
| No customer workload plan is approved or applied. | In scope |

## Acceptance status

The narrowly scoped grant and source-level regression are implemented. The final hosted CI run passed all eight jobs; the root cause is confirmed by the failed protected apply. The failed apply partially changed control-plane resources, so the next protected plan must reconcile actual state before any retry.

## Tests / validation performed

- Hosted apply `52858368705` identifies the blocker; no local test suite will be run for this Nova release work.
- `git diff --check` — passed.
- Initial CI run `52863485979` skipped all jobs because it evaluated while the PR was still marked draft; it is not validation. The PR is now ready, and a new synchronize run will provide the required hosted checks.
- Hosted CI run `52863666404` found that the ticket heading must be exactly `## Current repo state`; the Python and local end-to-end jobs failed only because the repository ticket checker could not find that required heading. The heading is corrected.
- Hosted CI run `52864606646` found that the research heading must be exactly `## Research / references used`; Python and local end-to-end also failed on that documentation requirement. This ticket now uses all required headings.
- Hosted CI run `52865646773` found the required heading `## Work planned for the PR`; it is corrected now.
- Hosted CI run `52866563880` passed all eight jobs on implementation commit `ad33b347da9d4fe513970c4dcedb9622938d0416`.
- A final docs-only ticket update now records that result; no local test suite was run.

## Evidence files produced

- `docs/tickets/ticket973.md`

## Boundaries

- Do not grant `s3:DeleteBucket`, object read/write/delete, or wildcard bucket access.
- Do not reuse the failed saved Terraform plan for another apply attempt.
- Do not apply or approve any customer workload plan.

## Follow-up work

After merge, verify the exact state after the partial failed control-plane apply with a new protected plan. Only then consider a fresh reviewed apply; then continue with the hosted review-only customer plan smoke.
