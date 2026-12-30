# ticket965 — catch stale role templates before the protected plan

PR: https://github.com/Bepoadewale/davdeploy/pull/965
Branch: codex/terraform-plan-canary-template-preflight

## Problem / goal

Move customer role-template consistency checks into the read-only hosted environment preflight so a stale GitHub Actions variable is found before a protected Terraform plan starts.

## Current repo state

- Protected plan run `52721217287` passed the same-commit AWS canary, then stopped in configuration validation before Terraform initialization or saved-plan creation.
- `NOVA_APPLY_ROLE_TEMPLATE_URL` pointed at a previous immutable template key; the checked-in `customer-nova-apply-role.yaml` had a different content hash.
- The environment canary did not validate these template inputs, so it reported success despite the setup mismatch.
- The plan workflow allows one run per release-candidate commit, so the mismatch required a new candidate commit.

## Research / references used

- `infrastructure/cloudformation/customer-nova-apply-role.yaml`
- Hosted canary and protected-plan logs for runs `52720776261` and `52721217287`.
- `tests/test_terraform_workflows.py`

## Work planned for the PR

- Add the discovery, connection and apply-role template URLs to the read-only environment canary.
- Verify each configured URL ends in the content-hash key for its current checked-in template.
- Keep the protected plan's duplicate validation as a final fail-closed check.
- Add a workflow contract test for the early template checks.

## Acceptance criteria

- A stale, missing or empty customer-template URL fails the canary with a concise named check.
- Current immutable content-hash URLs pass the canary.
- The protected plan still independently rejects stale template URLs.
- Hosted CI passes on the final candidate.

## Acceptance status

Met: PR #965 merged. Its targeted `nova-contracts` check passed. Merged-main CI later exposed unrelated runtime-capability contract failures from PR #964; PR #966 tracks those failures.

## Tests / validation performed

- Hosted targeted `nova-contracts` check passed at PR head `4354db27070c08a0dd48c5213df19f0c62cc670a`.
- No local test suite was run.

## Evidence files produced

- `docs/tickets/ticket965.md`
- `docs/test/test965.md`

## Boundaries

The canary checks URL-to-source hash consistency. The protected plan retains its independent check. A passing canary does not prove customer stack role trust, customer workload permission preflight, or workload execution.

## Follow-up work

Use the canary and protected plan sequence after the current Nova container release candidate has green main CI.
