# Tenant isolation evidence

Authenticated requests take their organization ID from the verified principal.
Customer-supplied organization IDs do not select the tenant. Workspace-owned
projects, settings, plan revisions, generated-plan runs, saved-plan artifacts,
and execution evidence are looked up with both the resource ID and the
principal's organization ID. Cross-organization lookups use the same
not-found response as missing records.

The regression suite covers these boundaries:

- Projects: `tests/test_product.py::test_tenant_cannot_read_another_organization_project`.
- Workspace members and invitations: `tests/test_product.py::test_workspace_invitation_controls_are_tenant_scoped_and_admin_only`.
- Application settings and customer-secret references: `tests/test_app_settings.py::test_application_settings_and_secret_operations_are_tenant_scoped`.
- Generated plan requests: `tests/test_nova_plan_runs.py::test_plan_run_is_not_visible_across_organizations`.
- Saved-plan artifacts: `tests/test_generated_plan_review.py::test_submitted_generated_plan_persists_and_waits_for_cost_evidence`.
- Customer workload execution evidence: `tests/test_customer_plan_review.py::test_cloud_execution_run_is_admin_only_and_blocked_by_default` checks that a foreign organization cannot read a run's evidence.
- Worker concurrency: `tests/test_nova_plan_runs.py::test_concurrent_worker_wakeups_claim_a_queued_run_once` verifies a queued run is claimed once.

Customer-facing APIs return tenant-scoped run status and bounded failure
summaries. They do not expose raw CodeBuild or CloudWatch log streams. Operators
use their own AWS access for infrastructure logs; adding a customer log viewer
must scope the run and log reference to the authenticated organization before
retrieving any log content.

These tests are regression evidence for the covered service paths. They do not
replace a separate review of every new endpoint or prove isolation against a
compromised operator credential.
