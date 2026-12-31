# ticket987: workspace deletion leaves failed exports and orphaned secrets

PR: #987
Branch: deletion-sweeps

## Problem / goal
The live Release 4 deletion drill (tenant 9ae09b8d) COMPLETED with 124 rows and 1 object version deleted, yet left:
- three export versions under the workspace's export prefix, from a failed export whose request recorded no key;
- the ExternalId secret of a connection disconnected before #985, which no row referenced.
The completion record therefore claimed a deletion it had not finished.

## Current repo state
- Deletion removes S3 versions only at keys recorded on rows, and secrets only by row references.

## Research / references used
- Export request bc645e7e FAILED after uploading three versions; deletion request for the same tenant COMPLETED.
- `tests/test_terraform_operations_bootstrap.py` forbids `Resource = "*"` in the lifecycle policy, so no ListSecrets.

## Work planned for the PR
- `export_tenant_prefix`: every export of a workspace is under `workspace-exports/<sha256(org)>/`. Deletion removes every version and delete marker there, then verifies none remain (fails closed otherwise).
- `swept_organization_secret_references`: the workspace's audit events name every connection and project it had; each secret name is derived from the ID under the workspace's prefix and looked up with the existing prefix-scoped DescribeSecret.
- `delete_organization_rows` accepts S3 and Secrets Manager clients.

## Acceptance criteria
- Unrecorded export versions and secrets of the workspace are deleted; another workspace's are never listed or touched.

## Acceptance status
Met in tests; hosted re-check on the next deletion drill.

## Tests / validation performed
- tests/test_customer_data_deletion.py: 6 passed (3 new: prefix sweep, fail-closed, audit-derived secrets).
- Full suite: 3721 passed, 1 skipped. make lint and doc conventions passed.

## Evidence files produced
- None.

## Boundaries
- No new IAM grants.

## Follow-up work
- Re-run the deletion drill on a fresh disposable tenant after deploy.
