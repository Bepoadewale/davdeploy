# ticket985: Release 4 live drill fixes

PR: #985
Branch: release4-offboarding-fixes

## Problem / goal
The first live Release 4 drills, run on a disposable second tenant, found two defects:
- Every customer data export failed with `EXPORT_STORAGE_ERROR`. The worker uploads the export and then HEADs the exact version it wrote; that needs `s3:GetObjectVersion`, which `davdeploy-api-customer-data-lifecycle` did not grant. IAM simulation: PutObject allowed, GetObject allowed, GetObjectVersion implicitDeny. The 15-minute download link names the version too.
- Disconnecting an AWS account removed the connection row but left its ExternalId secret in Secrets Manager.

## Current repo state
- `ExportCustomerDataObjects` granted `s3:GetObject` and `s3:PutObject` only.
- `disconnect_cloud_connection` deleted discovery jobs, inventory snapshots and the row.

## Research / references used
- Hosted export request bc645e7e (tenant 9ae09b8d): FAILED, EXPORT_STORAGE_ERROR, three uploaded versions under its prefix.
- Revocation drill connection 1d390254: verified, disconnected (204), stack deleted, role absent; its external-id secret still present.

## Work planned for the PR
- Grant `s3:GetObjectVersion` on `workspace-exports/*` in the operations-bootstrap managed policy.
- `ConnectionSecretStore.delete_external_id`; disconnect deletes the secret before the row, and the audit records `external_id_deleted`.
- Docs: the disconnect steps say so; step 5 no longer claims data requests are unprocessed.

## Acceptance criteria
- After the bootstrap apply, a hosted export reaches READY and downloads.
- A disconnect leaves no external-id secret; a failed deletion keeps the connection.

## Acceptance status
Met in tests; hosted re-run after the bootstrap apply and deploy.

## Tests / validation performed
- tests/test_connection_offboarding.py (4) and the bootstrap policy test.
- Full suite: 3718 passed, 1 skipped. make lint and doc conventions passed.

## Evidence files produced
- None in the repository.

## Boundaries
- One read action added to one prefix; secret deletion uses the existing DeleteSecret grant.

## Follow-up work
- Apply the operations bootstrap from a reviewed saved plan, then re-run the export and deletion drills.
