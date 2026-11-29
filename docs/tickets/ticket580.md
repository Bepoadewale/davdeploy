# ticket580 — Actionable Lambda secret-reference repair feedback

PR: #580
Branch: `fix/nova-lambda-secret-feedback-580`

## Problem / goal

The deployed v38 hosted plan-only run failed before Terraform planning after
Nova's one bounded repair left a secret-like literal in a Lambda environment
variable. The safe feedback already identifies the resource and location, but
refers back to an example elsewhere in a long prompt. Make the allowed database
secret flow explicit in the location-specific repair hint, and state when the
contract cannot safely express another required secret.

## Current repo state

- Backend main and hosted control plane are at
  `dc885d907742994d6dea6ae44ea771381d0835b1` (PR #579).
- The v38 run `352e50b5-4151-4fea-8950-21b5f7c84976` failed before Terraform
  planning after two attempts/one repair. No artifact or plan was created; the
  source revision remains submitted and unapproved.
- Safe diagnostics identify `credential_value` / `secret_field` on
  `aws_lambda_function` at `lambda_environment_variable`; no proposal, field
  name, or literal value was retrieved.
- The control-plane release apply and migrations succeeded; `/healthz` returned
  HTTP 200; six Lambda package hashes matched the exact release ZIP.

## Research / references used

- `GeneratedDeploymentProposal` permits a `secret_reference` output only for
  an RDS managed master secret, at
  `master_user_secret[0].secret_arn`.
- A Lambda secret reference must be a typed `resource_reference` in an
  environment variable whose name ends with `_SECRET_ARN` and must match the
  declared resource ID, output path, and value type exactly.
- Existing generation and repair task text contains the complete pattern, but
  the location-specific feedback says only to use the example “shown in the
  task”; the hosted v38 repair still failed.

## Work planned for the PR

- Put the exact RDS managed-secret output and Lambda environment reference shape
  into the fixed `lambda_environment_variable` repair guidance.
- State that the pattern applies only when the database requirement exists;
  otherwise preserve the requirement and report a limitation rather than
  inventing secrets, resources, or weakening authentication.
- Bump prompt version and add focused tests proving repair feedback is fixed,
  bounded, and redacted.
- Keep all contract validators, plan policy, permissions, approval gates, and
  execution behavior unchanged.

## Acceptance criteria

- [x] Lambda environment feedback includes a complete valid typed reference
  pattern and exact RDS managed-secret output contract.
- [x] Feedback preserves unsupported non-database secret requirements by
  directing Nova to report a limitation; it never suggests a literal or
  fabricated secret.
- [x] Sanitization excludes generated field names and values; trusted inputs
  and bounded repair limits remain unchanged.
- [x] Focused tests, full verification, and documentation conventions pass.
- [x] Automated review found no issues on implementation head `52d4931`; all
  seven required GitHub CI checks passed on final evidence head `b591ce74` in
  run `46216083232`, including GitHub-hosted `local-e2e`.
- [ ] After merge/deployment, one fresh same-digest unapproved plan-only result
  is recorded.

## Acceptance status

Implementation is locally verified at
`3ef464fc8cc57c47c89d0c8ab16d556e5ae4cdb4`. Focused suites passed 174 tests;
full `make verify` passed 2,132 tests plus Ruff, Actions configuration, OpenAPI,
and Compose syntax. Documentation conventions and diff checks pass. Review, CI,
release, and the v39 hosted plan-only attempt remain pending. No customer plan
is approved; no customer workload has been applied, destroyed, or certified.

## Tests / validation performed

See `docs/test/test580.md`.

## Evidence files produced

- `docs/test/test580.md`

## Boundaries

Do not retrieve or persist raw model proposals, generated field names/values,
plans, state, credentials, or signed URLs. Do not weaken validators, policy,
approval requirements, or authentication. Do not approve/apply/destroy a
customer workload.

## Follow-up work

Merge through the PR workflow, deploy the exact merge SHA through the protected
saved-plan release, verify it, and issue one fresh same-digest unapproved
plan-only request. At a valid costed plan, pause and ask the user for
customer-plan approval.
