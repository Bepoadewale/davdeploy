# ticket599 — Clarify literal IAM role names in plan-access repair

PR: #599
Branch: `fix/nova-plan-access-role-name-599`

## Problem / goal

After PR #598's exact release, fresh hosted v56 generation advanced past the
API Gateway route target and failed before CodeBuild/Terraform with sanitized
`plan_access_profile_mismatch` feedback for `aws_iam_role.arguments.name`.
Tighten only the bounded repair instructions: require an exact literal role
name, put typed role references only on declared policy `role` arguments, and
preserve all trust, permission, ownership, and customer requirements. Do not
weaken the fixed plan-access validator or expose generated values.

## Current repo state

- Backend main/control plane is PR #598 merge
  `f856e1f8e7869cd78a968ca7bf410e7f1d9a5251`; protected plan `46391404202`
  and apply `46392526412` succeeded, migrations completed, `/healthz` was
  HTTP 200, and all six Lambda hashes matched the exact release ZIP.
- Source architecture plan `17caa57d-a5f1-4ab9-9f30-9eb1179789cb` remains
  `APPROVAL_REQUIRED`; its content digest is
  `fd5fe3df754750cbb62ab06c4d41c125d0aa3c12bb7304917f5ed3905f272d14`.
- Submitted revision `90d1e301-d584-478e-8275-641b19a72d09` has the same
  digest, `decision=null`, and `UNEXECUTED_APPROVAL_ONLY`.
- Hosted v56 run `2d5d0e48-8cb7-47ef-9b90-75ee15541cf9` failed before
  CodeBuild/Terraform: two attempts/one semantic repair; 18,673 input tokens,
  4,673 output tokens, 29,344 ms; cost unavailable. Sanitized feedback:
  `plan_access_profile_mismatch`, `unsafe_resource_scope`, resource
  `aws_iam_role`, field `name`. No raw proposal, artifact, saved plan, or
  workload resources were retrieved or created.
- The bounded plan-access repair already tells Nova to use a literal role name.
  This package makes explicit that the role's own `name` cannot be a reference,
  and shows where the declared output and typed policy reference belong.

## Research / references used

- `apps/api/src/davdeploy/nova_plan_access.py` defines the exact accepted
  resource-name and declared-reference rules for IAM role read scoping.
- `apps/api/src/davdeploy/terraform_generation.py` contains the fixed
  `unsafe_resource_scope` and field-specific feedback allowlists.
- The locked AWS provider schema remains the source of truth for the declared
  `aws_iam_role.name` output path and `aws_iam_role_policy.role` arguments;
  Nova guidance does not override schema validation.

## Work planned for the PR

- Strengthen only fixed `aws_iam_role.arguments.name` repair guidance and bump
  the generation prompt version.
- Add tests proving the repair guidance requires an exact literal role name,
  declares a `name/resource_name` output for dependents, and puts references
  on `aws_iam_role_policy` or attachment `role` fields.
- Keep plan-access authorization, provider validation, IAM trust/permissions,
  resource limits, and deployment behavior unchanged.
- After exact protected release verification, submit one new review-only
  revision with the same digest and request one plan-only run. Keep approval
  null and never apply/destroy the customer workload.

## Acceptance criteria

- [ ] Fixed feedback clearly rules out reference objects in the role's own
      `name` and provides a valid role name/output/reference shape.
- [ ] The repair does not broaden planner IAM or alter role trust/permissions.
- [x] Focused tests, full verification, docs conventions, and diff checks pass.
- [x] Implementation commit `ca48e07e` passed all seven checks in run
      `46398414117`; automated code review completed with no findings.
- [ ] Exact protected deployment/migration/identity checks pass.
- [ ] One hosted v57 plan-only outcome is recorded with no approval/apply or
      customer workload claim; follow-up is chosen from safe diagnostics.

## Acceptance status

- [x] PR #598's v56 hosted failure and exact release evidence recorded in
      `docs/test/test598.md`.
- [x] Prompt guidance and focused/full local verification pass: 192 focused
      tests; full `make verify` has 2,192 passing tests, Ruff, Actions config,
      OpenAPI, Compose syntax, docs conventions, and diff checks.
- [x] Implementation commit `ca48e07e` passed all seven required checks in
      run `46398414117`; automated code review completed with no findings.
- [ ] Protected deployment.
- [ ] Hosted v57 plan-only outcome.

## Evidence status

- [x] PR #598's v56 hosted failure and exact release evidence recorded in
      `docs/test/test598.md`.
- [ ] Implementation/local verification.
- [ ] CI/review and protected deployment.
- [ ] Hosted v57 plan-only outcome.

## Tests / validation performed

Focused tests: 192 passed. Full `make verify`: 2,192 passed; Ruff, Actions
configuration, OpenAPI snapshot, and Compose syntax passed. Documentation
conventions and `git diff --check` passed. PR implementation commit
`ca48e07e15a4ca251c550f7a256f9d4d5574c17d` passed all seven checks in
`46398414117`, and automated review found no issues. The evidence update will
receive its own CI run. Protected deployment and hosted v57 plan-only outcome
are pending.

## Evidence files produced

- `docs/test/test599.md` records the v56 baseline and will record the v57
  outcome.
- `docs/test/test598.md` and `docs/tickets/ticket598.md` preserve PR #598's
  exact deploy and hosted generation evidence.

## Boundaries

- No local Compose stack. `local-e2e` runs on GitHub Actions.
- Do not retrieve raw model output, customer proposal, saved plan, Terraform
  state, credentials, or signed artifact links.
- No customer plan decision, apply, destroy, or GPU certification.
- Continue preserving the submitted revisions and failed v55/v56 runs as audit
  evidence.

## Follow-up work

After the hosted v57 result, continue from safe diagnostics. A valid saved plan
must still prove the composed API, private storage, database read/write, async
processing, live regional pricing, and enforced security policy before any
customer plan decision or workload apply is considered.
