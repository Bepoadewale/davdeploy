# ticket593 — Preserve safe reference feedback when outputs are omitted

PR: #593
Branch: `fix/nova-missing-output-feedback-593`

## Problem / goal

The deployed v50 hosted plan-only run failed before Terraform planning with
`unknown_reference_output`. Its sanitized feedback included only the fixed
issue and generic guidance; the safe target, consumer, and reference categories
were absent. Source review found that `GeneratedResource.outputs` is optional
and defaults to an empty tuple, while the feedback classifier skipped a target
when the raw proposal omitted `outputs`. Add bounded feedback for that valid
empty-output shape, without exposing proposal values or weakening validation.

## Current repo state

- Main/deployed source is PR #592 merge
  `792aebd21a1db4cd9eda4b048668fadabdf3a992`; its protected saved-plan apply,
  migrations, health check, and six Lambda package hashes were verified.
- Hosted v50 plan-only run
  `bf975284-a236-4b86-8a50-7184495d7ce1` is terminal `FAILED` with
  `NOVA_GENERATION_FAILED` / `proposal_invalid`, prompt v50, two attempts and
  one repair. Sanitized feedback reports `unknown_reference_output` but no
  safe categories. It created no artifact, Terraform plan, CodeBuild run, or
  customer workload resource.
- The same-account plan-only connection and submitted review revision remain
  unapproved. The architecture still omits required private storage,
  relational data, and asynchronous work and uses fixture pricing. This PR
  does not make that architecture acceptable.

## Research / references used

- `GeneratedResource.outputs` in
  `apps/api/src/davdeploy/generated_deployment_contract.py` is optional and
  defaults to an empty tuple.
- `_unknown_reference_output_categories` in
  `apps/api/src/davdeploy/terraform_generation.py` is the allowlisted
  sanitizer for this error. It must never return resource IDs, output names,
  argument paths, or generated values.
- The pinned AWS provider schema remains authoritative for any output used in
  a Terraform plan.

## Work planned for the PR

- Treat a missing raw `outputs` field as an empty output list in the
  diagnostic classifier, matching the strict contract's default.
- Return only fixed target, consumer, and reference-type categories; omit
  declared-output categories when none exist.
- Give Nova precise bounded guidance for a target with no declared outputs:
  preserve requirements and identities, use only provider-schema-backed
  outputs, and report limitations instead of inventing paths.
- Add a regression test proving the feedback and retry document contain no
  proposal-controlled identifiers or field names.
- Bump the prompt version to v51 because the repair feedback sent to Nova
  changes.

## Acceptance criteria

- [x] Omitted outputs produce safe categories and fixed no-output guidance.
- [x] Sensitive proposal values, IDs, output names, and argument paths remain
  absent from feedback and retry input.
- [ ] Unknown outputs still fail closed; provider-schema and policy validation
  are unchanged.
- [x] Prompt version and regression expectations identify v51.
- [x] Focused tests and full `make verify` pass.
- [x] Documentation conventions and `git diff --check` pass.
- [ ] GitHub checks and review pass.
- [ ] After merge and exact control-plane deployment verification, one fresh
  unapproved plan-only run records the v51 result. No customer workload is
  approved or applied.

## Acceptance status

- [x] Implementation and local validation complete.
- [ ] Final-head CI and review pass.
- [ ] Protected deployment and exact release identity verified.
- [ ] Fresh hosted v51 plan-only result recorded.

## Tests / validation performed

- Focused tests:
  `PYTHONPATH=apps/api/src /Users/adewale/Projects/davdeploy/.venv-pr399/bin/python -m pytest tests/test_terraform_generation.py tests/test_nova_plan_runs.py tests/test_customer_plan_review.py -q`
  — 188 passed, one existing Starlette deprecation warning.
- Full verification:
  `GITHUB_PR_NUMBER=593 make verify PYTHON=/Users/adewale/Projects/davdeploy/.venv-pr399/bin/python VENV=/Users/adewale/Projects/davdeploy/.venv-pr399`
  — 2,157 passed; Ruff, Actions configuration, OpenAPI snapshot, and Compose
  configuration passed.
- Documentation conventions:
  `GITHUB_PR_NUMBER=593 /Users/adewale/Projects/davdeploy/.venv-pr399/bin/python scripts/check_doc_conventions.py`
  — passed.
- `git diff --check` — passed.

## Evidence files produced

- `docs/test/test593.md`

## Boundaries

- No hosted run retry, customer approval, Terraform apply/destroy, or workload
  resource creation is part of the code change.
- Keep the unrelated open draft PR #519 unchanged.
- Do not claim a valid costed plan or GPU readiness from this feedback fix.

## Follow-up work

- Reconcile the next hosted generation result. A plan artifact must still be
  inspected for required architecture, actual pricing, account/region,
  ownership, and policy before it can be considered for customer review.
- Continue the shared hosted lifecycle milestone only after a valid plan and
  required user decision are reached.
