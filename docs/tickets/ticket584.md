# ticket584 — Correct Nova Lambda secret-reference placement guidance

PR: #584
Branch: `fix/nova-secret-reference-placement-584`

## Problem / goal

The deployed v42 hosted Nova attempt rejected the proposal because its typed
RDS managed-secret reference was placed in a non-environment Lambda argument.
The deterministic validator correctly rejected it. Add fixed, schema-bound
repair guidance that puts the reference only in the Lambda environment variable
map and preserves the declared secret output and resource graph. Do not weaken
the validator or expose model-generated values in repair feedback.

## Current repo state

- Main and deployed control plane are at `54fe1a64a54869448343496a26c306f9e34e9c18` (PR #583).
- Protected plan `46271373886` and exact saved-plan apply `46272050301` succeeded.
  The plan had 0 adds, 8 changes, 0 destroys; permission actions/conditions
  were unchanged. Migrations passed and `/healthz` returned HTTP 200.
- Fresh v42 run `952553d4-b492-4615-b15c-bb99481adfd6` failed before CodeBuild
  or Terraform with `invalid_secret_reference_location`; safe feedback identifies
  Lambda `arguments` and requires `environment[0].variables.<NAME>_SECRET_ARN`.
  No artifact or customer workload resource was created.
- Revision `1c8872da-b94f-49d0-a06a-f5e1eaa09ec1` has the same digest as the
  prior same-workload reviews, remains `SUBMITTED`, decision null, and
  `UNEXECUTED_APPROVAL_ONLY`.
- The root checkout has protected untracked files and is not used for edits.
  Implementation is isolated in `/private/tmp/davdeploy-nova-secret-reference-placement-584`.

## Research / references used

- HashiCorp AWS provider documents `aws_lambda_function.environment.variables`
  as the environment-variable map:
  https://registry.terraform.io/providers/hashicorp/aws/6.37.0/docs/resources/lambda_function
- The repository's pinned provider schema and `terraform_generation.py`
  determine the accepted typed-reference structure and validation path.
- Preserve the fixed secret-reference validator, IAM policy, plan approval,
  state, and execution boundaries.

## Work planned for the PR

- Give Nova an exact schema-valid example for a declared managed database
  secret output referenced only from `aws_lambda_function` environment variables.
- Ensure bounded repair feedback points to the allowed location without
  including generated resource IDs, output names, field values, or secret data.
- Add order-sensitive regressions for misplaced references and the valid
  environment-variable shape; preserve fail-closed behavior.
- Deploy through the protected saved-plan workflow, then run one fresh
  same-digest v43 hosted plan-only attempt and record its safe outcome.

## Acceptance criteria

- [x] Invalid secret-reference placement returns actionable, allowlisted guidance.
- [x] The valid Lambda environment reference passes typed-reference checks.
- [x] Repair cannot change secret outputs, add resources, or weaken validators/policy.
- [x] Focused tests, full verification, documentation checks, and diff checks pass locally.
- [x] Implementation-head GitHub CI run `46274038381` passed all seven checks;
  automated review found no findings on `32e32b7d`.
- [x] Evidence-head GitHub CI run `46274482266` passed all seven checks on
  `313470df`.
- [ ] One post-deployment v43 hosted plan-only outcome is recorded; approval and apply remain separate.

## Acceptance status

- [x] Implementation and local validation complete.
- [x] Automated review found no code findings on implementation commit `32e32b7d`.
- [x] Required GitHub CI passed on both implementation and evidence heads.
- [ ] Hosted post-deployment v43 attempt pending.

## Tests / validation performed

- `PYTHONPATH=apps/api/src .venv-pr399/bin/pytest tests/test_terraform_generation.py -q`: 96 passed.
- `GITHUB_PR_NUMBER=584 make verify PYTHON=.venv-pr399/bin/python VENV=.venv-pr399`: 2,140 passed; Ruff, Actions configuration, OpenAPI snapshot, and Compose syntax passed.
- `GITHUB_PR_NUMBER=584 python3 scripts/check_doc_conventions.py` and `git diff --check` passed.
- v42 hosted plan-only run failed during proposal generation before CodeBuild or Terraform.
- No local Compose stack, Terraform mutation, approval, or customer workload apply was started.

## Evidence files produced

- `docs/test/test584.md`

## Boundaries

- Do not widen allowed resources, arguments, IAM, or credentials.
- Do not approve or apply a customer workload from this PR.
- Preserve failed runs and audit evidence; do not delete local or AWS resources.

## Follow-up work

- Inspect the v43 result. If it produces a complete costed plan, review the exact
  plan and ask the user to approve that plan before applying it.
- Continue through hosted API, storage, database, async processing, recovery,
  destroy, and independent-absence proof before starting the GPU journey.
