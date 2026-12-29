# Customer data inventory for export and deletion

This is the implementation inventory for Release 4 data requests. A model's
`organization_id` identifies rows that belong directly to a workspace; it is not, by itself, proof
that every related record or external object has been included in an export or removed by a delete.

## Directly tenant-scoped database records

The current SQLAlchemy models attach these tables directly to an organization:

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

The organization row itself is in `organizations`. Several child tables are linked through project,
plan, run, or connection identifiers rather than directly through `organization_id`; a processor
must follow those foreign-key relationships too.

## Data outside the primary rows

- S3 objects referenced by generated plan artifacts, Terraform remote state, builds, or execution
  results may remain after a database row is removed. Deletion must use verified object keys and
  versions, not broad bucket-prefix deletion.
- GitHub App installation and AWS CloudFormation role stacks belong to the customer. Disconnecting
  the metadata does not uninstall or delete them; follow
  [`customer-aws-connection.md`](architecture/customer-aws-connection.md).
- CloudWatch logs, database snapshots, backups, and audit records have separate retention controls.
  A data request must state which records are preserved for security, support, billing, or legal
  retention and when they expire.
- API credentials and invitation tokens are stored as digests. These digests are never included in
  an export; credential revocation and invitation cancellation are required on deletion.

## Processor requirements

Before the product reports completion, its processor must:

1. Resolve the requesting organization from the durable request record and verify the requester was
   an organization administrator at request time.
2. Export an explicit, versioned allowlist of workspace data. Exclude token/credential digests,
   internal secrets, and unrelated tenants; include data reachable through owned child records.
3. Deliver the export through an authenticated, expiring link and record its checksum, scope,
   expiry, and delivery result without copying the export contents into audit logs.
4. For deletion, show the customer the exact scope and retained exceptions, require an explicit
   confirmation, revoke the workspace's product credentials, remove database rows and verified
   object data idempotently, then verify the scoped inventory is empty.
5. Keep a minimal non-identifying completion tombstone and preserve only the documented records
   whose retention period has not expired.

## Current status

The API currently stores tenant-scoped requests with state `REQUESTED`; the Settings page shows
that state truthfully. There is no operator queue, export allowlist/renderer, expiring delivery,
deletion processor, object-version inventory, or completion verifier. This inventory makes the
remaining B10 work explicit; it does not claim export or deletion is complete.

Backend CI compares the documented table list with the SQLAlchemy model metadata. Any change that
adds an organization-scoped table must update this inventory in the same change.
