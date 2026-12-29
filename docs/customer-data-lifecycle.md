# Customer data requests

Workspace administrators can request an export or deletion of workspace data through the Settings
page or the authenticated API:

- `POST /api/v1/data-lifecycle` with `{"request_type":"EXPORT"}` or `{"request_type":"DELETE"}`
  records a request. Export requests are queued for the durable worker; deletion requests remain
  pending support review.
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

A deletion request remains `REQUESTED`. It does not remove workspace data, customer AWS role stacks,
or the GitHub App. Contact `support@davdeploy.tech` to arrange review; do not treat the request
record as a deletion receipt. The Settings page displays the recorded state and offers the download
link after an export is ready.

The request record contains its type, state, requester identity in the protected database, and
creation time. The customer list response omits the requester identity and internal detail. Access
to request creation and history is limited to workspace administrators. Audit events record the
request without copying customer data into the audit event.

The current data inventory, including tenant-owned database tables and external objects that need
separate handling, is documented in
[`customer-data-inventory.md`](customer-data-inventory.md).

## Completion evidence required

For export, `READY` means the object version, checksum, encryption and size were verified; the
workspace administrator must still use the signed link before it expires. For deletion, an operator
must verify requested scope, retention exceptions, data removal and external object cleanup before
confirming completion. Automated deletion verification and a deletion completion transition remain
open Release 4 work.
