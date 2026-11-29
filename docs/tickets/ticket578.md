# ticket578 — Bounded unsupported resource type feedback

PR: #578
Branch: `fix/nova-unsupported-type-feedback-578`

## Problem / goal

The deployed v36 hosted plan-only run `8a3cd6c2-d929-42c4-9574-89e8cd664f49`
failed before Terraform planning with `plan_access_profile_mismatch` and the
safe category `unsupported_resource_type`. The feedback listed all supported
types but did not identify which generated resource type failed. Add bounded,
sanitized feedback identifying only the rejected AWS resource type labels so
Nova can repair a compatible proposal or state the limitation.

## Current repo state

- Backend main and deployed control-plane source are
  `6aff389f08792ca2e02723d92fef3571b48b90cd` (PR #577).
- Protected plan `46206239960` and exact saved-plan apply `46206687017` passed;
  API health is HTTP 200 and six control-plane Lambda code hashes match.
- AWS account `654654474502` is verified; Terraform monitor has 75 records and
  zero active operations.
- Hosted v36 run used two bounded attempts and one repair, then failed before
  a CodeBuild plan or artifact. No customer plan decision or workload mutation
  occurred. The source revision remains unapproved.

## Research / references used

- `apps/api/src/davdeploy/nova_plan_access.py` computes the exact unsupported
  resource types before rejecting a proposal, but currently raises a generic
  error.
- `apps/api/src/davdeploy/terraform_generation.py` already sanitizes
  `observed_resource_type` and fixed plan-access categories; the repair prompt
  lists supported types but receives no rejected type.
- `docs/test/test577.md` records the release and v36 hosted failure.

## Work planned for the PR

- Preserve the exact unsupported types in a bounded internal validation result.
- Send and persist only a short, sorted list of schema-shaped AWS resource type
  labels; exclude IDs, names, arguments, paths, and values.
- Give Nova fixed guidance to correct only those types when behavior is
  preserved, or report the unsupported requirement.
- Add positive, multi-type, length, and hostile-input sanitization tests.
- Keep the allowlist, policy, credentials, approvals, and execution behavior
  unchanged.

## Acceptance criteria

- [x] Repair feedback identifies the rejected type labels without proposal data.
- [x] Diagnostic persistence accepts only bounded AWS type labels.
- [x] Unsupported and hostile feedback remains fail-closed; policy is unchanged.
- [x] Focused tests, full verification, documentation checks, automated review,
      and required GitHub CI pass. All seven checks passed on the final evidence
      head in run `46208772695`; code review found no issues on implementation
      head `1666e69d`.
- [ ] After deployment, a fresh same-digest unapproved hosted plan-only result
      is recorded.

## Acceptance status

Implementation, 203 focused tests, the 2,130-test full suite, lint, Actions
configuration, OpenAPI, Compose syntax, documentation conventions, and diff
checks pass. Automated review found no issues and all seven required checks
passed on final evidence head `15b568ce` (run `46208772695`); implementation-head
run `46208305601` also passed. The hosted v36 run is failed and must not be retried.
The next run must use a new submitted review revision with the same trusted
content digest and remain unapproved.

## Tests / validation performed

See `docs/test/test578.md`. No local Compose stack, AWS customer workload, or
Terraform mutation is part of this PR.

## Evidence files produced

- `docs/test/test578.md`

## Boundaries

Do not expose generated resource IDs, names, arguments, paths, values, raw
proposal/model output, credentials, plans, or state. Do not expand access,
weaken policy, approve a customer plan, apply/destroy a workload, or claim
certification.

## Follow-up work

Merge and deploy through the PR and protected saved-plan workflow. Create one
fresh same-digest submitted revision and run it plan-only. If an exact,
inspectable customer plan succeeds, stop for the user's customer approval
decision; do not self-approve.
