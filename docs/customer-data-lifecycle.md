# Customer data requests

Workspace administrators can request an export or deletion of workspace data through the Settings
page or the authenticated API:

- `POST /api/v1/data-lifecycle` with `{"request_type":"EXPORT"}` or `{"request_type":"DELETE"}`
  records a request.
- `GET /api/v1/data-lifecycle` lists requests for the caller's organization only.

Submitting a request does not produce an export or delete data. The API currently records each
request as `REQUESTED`; it does not yet provide an operator processing queue, downloadable export,
or automatic deletion job. Customers should contact `support@davdeploy.tech` to arrange processing
and should treat the request as pending until support confirms completion. The Settings page uses
the same wording and displays the recorded request state.

The request record contains its type, state, requester identity in the protected database, and
creation time. The customer list response omits the requester identity and internal detail. Access
to request creation and history is limited to workspace administrators. Audit events record the
request without copying customer data into the audit event.

The current data inventory, including tenant-owned database tables and external objects that need
separate handling, is documented in
[`customer-data-inventory.md`](customer-data-inventory.md).

## Completion evidence required

An operator must verify each requested scope against the retention schedule, record the processing
outcome in the support record, and confirm completion to the customer. A `REQUESTED` record is not
evidence of export delivery or deletion. Automated processing, deletion verification across the
database and object store, and an operator status transition remain open Release 4 work.
