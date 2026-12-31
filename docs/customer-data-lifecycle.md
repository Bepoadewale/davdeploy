# Customer data requests

Workspace administrators can request an export or deletion of workspace data through the Settings
page or the authenticated API:

- `POST /api/v1/data-lifecycle` with `{"request_type":"EXPORT"}` or `{"request_type":"DELETE"}`
  records a request. Export requests are queued for the durable worker. Deletion requests stop in
  `AWAITING_CONFIRMATION` until an administrator types the workspace-specific confirmation phrase.
- `POST /api/v1/data-lifecycle/{request_id}/confirm-delete` with the exact
  `confirmation_phrase` returned by the request creates the durable deletion authorization and
  wakes the deletion worker. Repeating a confirmed request is safe.
- `GET /api/v1/data-lifecycle` lists requests for the caller's organization only.
- `GET /api/v1/data-lifecycle/{request_id}/download` returns a short-lived download URL only when
  that organization's export is ready and the caller is a workspace administrator.

An export moves through `REQUESTED`, `PROCESSING`, and `READY` or `FAILED`. The worker writes a
versioned JSON database export to private S3 storage using server-side encryption, verifies the
object checksum and size, and records those values without copying file contents into audit logs.
Download links expire after 15 minutes. S3 lifecycle makes current export objects eligible for
removal after seven days and noncurrent versions after one day; S3 applies lifecycle expiration
asynchronously, so seven days is not an exact deletion timestamp. The export is limited to 25 MiB
and 50,000 rows; an oversized request fails without publishing a partial file. S3 object contents
and customer-owned AWS resources are not included.

Deletion moves through `AWAITING_CONFIRMATION`, `CONFIRMED`, `PROCESSING`, then `COMPLETED` or
`FAILED`. The worker ignores legacy `REQUESTED` deletion rows, and it never starts from the initial
button click alone. It removes the inventoried tenant database rows, exact versioned S3 objects under
validated tenant/run prefixes, every version under the workspace's own export prefix (including
those of a failed export), and DavDeploy-managed Secrets Manager values: those rows reference, and
the ExternalId or webhook secret of any connection or project its audit history names. It lists and verifies all versions and delete markers for each exact key; an incomplete
or conflicting inventory fails closed and requires support review. After successful verification,
only an anonymised organization row and a minimal completion record remain. The record lists
database-row, S3-version and managed-secret counts plus retention exceptions, but no requester
identity, workspace name, object key, or customer data. CloudWatch logs and database backups follow their configured
retention periods. Customer AWS resources and GitHub App installations remain under customer
control and are not removed by this operation.

The Settings page shows deletion scope and retained exceptions before asking for the typed phrase.
The customer request history shows the final state and verified deletion counts. A `FAILED` request
is not a deletion receipt; contact `support@davdeploy.tech` with its request ID for review.

The request record contains its type, state, requester identity in the protected database, and
creation time. The customer list response omits the requester identity and internal detail. Access
to request creation and history is limited to workspace administrators. Audit events record the
request without copying customer data into the audit event.

The current data inventory, including tenant-owned database tables and external objects that need
separate handling, is documented in
[`customer-data-inventory.md`](customer-data-inventory.md).

## Completion evidence required

For export, `READY` means the object version, checksum, encryption and size were verified; the
workspace administrator must still use the signed link before it expires. For deletion, the worker
verifies requested scope, retention exceptions, database removal, external object cleanup and
managed-secret deletion before recording completion. Live verification remains a separate Release 4
acceptance gate.
