# Customer data inventory for export and deletion

This is the implementation inventory for Release 4 data requests. A model's
`organization_id` identifies rows that belong directly to a workspace; it is not, by itself, proof
that every related record or external object has been included in an export or removed by a delete.

## Directly tenant-scoped database records

The current SQLAlchemy models attach these tables directly to an organization. The export worker
uses the matching explicit table allowlist in `customer_data_exports.py`; CI requires the list to
match this inventory and the ORM metadata:

- Identity and workspace: `users`, `workspace_invitations`, `api_credentials`,
  `workspace_subscriptions`, `organization_plan_rate_limits`.
- Product usage and support: `usage_records`, `support_tickets`, `data_lifecycle_requests`,
  `audit_events`.
- Projects and source connections: `projects`, `repository_connections`, `repository_analyses`,
  `github_app_installations`, `github_webhook_deliveries`, `cloud_connections`.
- Project configuration and deployment: `project_spend_limits`, `project_app_settings`,
  `project_push_deploys`, `push_deployments`, `environments`, `environment_outputs`,
  `observed_resources`, `incidents`, `recommendations`.
- Cloud inventory and planning: `cloud_inventory_snapshots`, `cloud_discovery_jobs`, `platform_jobs`,
  `workload_intents`, `architecture_plans`, `infrastructure_plans`,
  `infrastructure_plan_revisions`, `infrastructure_plan_decisions`, `desired_state_publications`,
  `terraform_plan_renders`, `cloud_readiness_preflights`, `terraform_plan_reviews`.
- Execution and artifacts: `generated_plan_runs`, `generated_plan_run_idempotency_keys`,
  `terraform_remote_states`, `generated_plan_artifacts`, `generated_plan_permission_preflights`,
  `generated_plan_approvals`, `cloud_execution_runs`, `cloud_execution_module_instances`,
  `deployment_plans`, `generated_plan_apply_runs`.
- Comments: `plan_comments`.

The organization row itself is in `organizations`. The export worker follows foreign keys from
these owned rows to child tables without `organization_id`, including deployment approvals,
execution jobs, and Terraform state lock/write/credential records. It does not follow references
back to a parent row or traverse from shared records into other organizations.

## Data outside the primary rows

- S3 objects referenced by generated plan artifacts, Terraform remote state, builds, or execution
  results are not copied into a workspace export. Their database references may appear. Deletion
  must use verified object keys and versions, not broad bucket-prefix deletion.
- GitHub App installation and AWS CloudFormation role stacks belong to the customer. Disconnecting
  the metadata does not uninstall or delete them; follow
  [`customer-aws-connection.md`](architecture/customer-aws-connection.md).
- CloudWatch logs, database snapshots, backups, and audit records have separate retention controls.
  A data request must state which records are preserved for security, support, billing, or legal
  retention and when they expire.
- API credentials and invitation tokens are stored as digests. These digests are never included in
  an export; credential revocation and invitation cancellation are required on deletion.

## Processor requirements

For an export, the processor must:

1. Resolve the organization from the durable request and accept requests only from workspace
   administrators.
2. Export the versioned table allowlist above, follow owned child rows, and redact credential,
   secret, token, password and sensitive environment-output fields.
3. Upload the JSON file to the private, versioned export bucket with server-side encryption; verify
   its S3 version, checksum and size before reporting `READY`.
4. Return a 15-minute signed download link only to an authenticated workspace administrator. The
   S3 lifecycle makes current files eligible for expiration after seven days and noncurrent
   versions after one day; expiration is asynchronous. Record hash, size, expiry and link issuance,
   never the URL or file contents, in audit events.
5. Reject exports larger than 25 MiB or 50,000 rows with a truthful failed state; do not publish a
   partial file.

For deletion, the processor still must show the customer the exact scope and retained exceptions,
require explicit confirmation, revoke workspace product credentials, remove database rows and
verified object data idempotently, verify the scoped inventory is empty, and keep only a minimal
non-identifying tombstone plus records whose documented retention period has not expired.

## Current status

Export requests are claimed by the durable worker and move through `REQUESTED`, `PROCESSING`, and
`READY` or `FAILED`. The worker builds the versioned database export, verifies its private S3
object, and offers a short-lived link to a workspace administrator. S3 object contents and
customer-owned AWS/GitHub resources are outside the export. A 25 MiB and 50,000-row maximum
applies. Current S3 objects become eligible for lifecycle expiration after seven days and
noncurrent versions after one day; S3 expiration is asynchronous. Deletion requests remain
`REQUESTED`; no deletion processor, object-version deletion inventory or completion verifier exists
yet. This is partial B10 evidence, not a claim that deletion is complete.

Backend CI compares the documented table list with the SQLAlchemy model metadata. Any change that
adds an organization-scoped table must update this inventory in the same change.
