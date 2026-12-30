# PR #965 — catch stale role templates before the protected plan

## Goal

Move customer role-template consistency checks into the read-only hosted environment preflight so a stale GitHub Actions variable is found before a protected Terraform plan starts.

## Current state

- Protected plan run `52721217287` passed the same-commit AWS canary, then stopped in configuration validation before Terraform initialization or saved-plan creation.
- The configured `NOVA_APPLY_ROLE_TEMPLATE_URL` points at a previous immutable template key; the checked-in `customer-nova-apply-role.yaml` now has a different content hash.
- The environment canary does not currently validate these template inputs, so it reported success despite the known setup mismatch.
- The plan workflow intentionally allows one run per release-candidate commit, so this pre-plan configuration failure requires a new candidate commit after it is fixed.

## Implementation in this candidate

- Add the discovery, connection and apply-role template URLs to the read-only environment canary.
- Verify each configured URL ends in the content-hash key for its current checked-in template, and stop before AWS service checks when any check fails.
- Keep the protected plan's duplicate validation as a final fail-closed check.
- Add a workflow contract test for the early template checks.

## Acceptance criteria

- A stale, missing or empty customer-template URL fails the canary with a concise named check.
- Current immutable content-hash URLs pass the canary.
- The protected plan still independently rejects stale template URLs.
- Hosted CI passes on the final candidate.

## Validation

- Hosted PR CI only; no local test suite.
- Exact failure and candidate evidence are in `docs/test/test965.md`.

## Boundaries

- This changes no AWS resources and does not relax plan, approval, tenant, or apply controls.
- The failed run created no saved plan and performed no Terraform mutation.
