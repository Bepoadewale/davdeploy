# ticket604 — reinforce combined Nova secret-reference repair

PR: #604
Branch: `fix/nova-lambda-secret-feedback-604`

## Problem / goal

After PR #603 deployed prompt v60, the fresh hosted plan-only run failed
proposal validation twice: a typed secret reference remained outside the
supported Lambda environment variable, and a resource object contained an
undeclared key. The validator correctly rejected the proposal. Make the
combined repair instruction more direct and add a regression that presents
both fixed feedback items together, without changing validation or policy.

## Current repo state

- Main is `e7d1cfb011bf161f9f07988d844391890ccd2bea`, including merged PR #603.
- PR #604 implementation commit is
  `f8be402dc77c2a53a221b6d25e601dfeacff9201`.
- Main CI `46431505699`, protected plan `46432464366`, and protected exact-plan
  apply `46433609133` succeeded. Database migration verification passed;
  `/healthz` returned HTTP 200; all six Lambda packages match the exact release
  ZIP for the merge SHA.
- Hosted v60 run `a0b481ae-d8d8-4667-b7ca-61639d27d429` failed before
  CodeBuild/Terraform. Its sanitized feedback was
  `invalid_secret_reference_location` (`lambda_other_argument`) and
  `extra_forbidden` on a resource object. No artifact or workload was created.
- Fresh review revision `a0b450de-e904-4d09-ac12-3547b3f63953` remains
  `SUBMITTED`, has the same source-plan digest, and has no approval decision.

## Research / references used

- `apps/api/src/davdeploy/terraform_generation.py` defines the prompt, safe
  validator feedback, and bounded semantic-repair loop. It already includes
  fixed guidance for the two failures individually; preserve those contracts.
- `tests/test_terraform_generation.py` covers secret-location feedback and
  extra resource keys separately. Add an offline combined-feedback regression.
- `docs/test/test603.md` records the exact deployment and hosted result without
  exposing model output, rejected values, plan/state bytes, or artifact URLs.

## Work planned for the PR

- [x] Add concise first-priority guidance for correcting both issues in one
      regenerated proposal: move the unchanged typed secret reference to the
      supported Lambda environment map and keep resource keys within the exact
      allowed set.
- [x] Add a regression proving both safe feedback items reach the same repair
      attempt, the prompt preserves all requirements, and no raw rejected key
      or value is exposed.
- [x] Bump the prompt contract version; do not change validators, allowed
      resources, policy, execution, or approval behavior.
- [x] Update `docs/test/test604.md` with local implementation evidence and
      pending hosted CI/deployment gates.
- [x] Focused tests (196 passed), full `make verify` (2,207 passed), docs
      conventions, and diff check pass.
- [x] Required CI run `46445609233` passes all seven checks and automated
      review on head `6b41ad4` reports no findings.
- [ ] After merge and exact protected deployment verification, submit one new
      same-digest unapproved revision and one plan-only run. Do not retry the
      terminal v60 run.

## Acceptance criteria

- [x] Combined safe feedback is covered in one bounded repair regression.
- [x] The prompt contract is versioned and policy/validator behavior is
      unchanged.
- [x] Required PR CI passes all seven checks and automated review is clean.
- [ ] Exact merged release is verified and one fresh post-deployment v61 run
      is recorded without approval or workload execution.

## Acceptance status

- [x] Implementation and regression tests pass locally.
- [ ] Required PR CI passes and review is clean.
- [ ] PR merges through GitHub.
- [ ] Exact merged release is protected-plan/apply verified.
- [ ] One fresh post-deployment plan-only result is recorded without approval
      or workload execution.

## Tests / validation performed

- Focused tests: 196 passed.
- Full `make verify`: 2,207 passed with lint, configuration, OpenAPI, and
  Compose syntax checks.
- Docs conventions and diff check: passed.
- Required GitHub CI and code review: pending.

## Evidence files produced

- `docs/test/test604.md` records implementation tests and hosted release gates.
- `docs/test/test603.md` records the triggering hosted run and deployed v60
  result.

## Boundaries

- PR evidence: `docs/test/test604.md`.
- Preserve PR #603's failed run and submitted unapproved review as audit
  evidence. Never retrieve raw Nova proposals, saved-plan/state values,
  credentials, or signed artifact URLs.
- Do not approve or apply the customer plan. Do not broaden provider schema,
  execution IAM, permissions, or accepted resource types. No customer workload
  or GPU readiness claim is made.

## Follow-up work

The goal's first valid inspectable hosted saved plan and all hosted lifecycle,
health, recovery, cleanup, and finite capability-matrix gates remain unmet.
