# ticket616 — constrain Nova's top-level proposal and resource labels

PR: #616
Branch: `fix/nova-tool-schema-constraints-616`

## Problem / goal

The deployed v70 run failed before CodeBuild. Sanitized feedback showed an unexpected top-level `proposal` field and repeated `string_pattern_mismatch` errors for `resources[*].name`. The generated tool schema did not close the top-level object and described `name` as an unconstrained string, even though deterministic validation requires a lowercase Terraform label. Add those missing schema constraints and regression tests; preserve strict local typed validation and arbitrary provider-validated Terraform argument maps.

## Current repo state

Backend `origin/main` is `64c221d1f9a52880611b1d973d9c42e2994a2980` (PR #615). Hosted v70 retry for run `e19340d2-0a8d-4239-90e0-a1094dc4e886` failed as `NOVA_GENERATION_FAILED` before CodeBuild; no artifact exists. The submitted same-content revision remains unapproved and execution is `UNEXECUTED_APPROVAL_ONLY`.

## Research / references used

- `apps/api/src/davdeploy/terraform_generation.py` and `tests/test_terraform_generation.py`.
- Sanitized v70 diagnostics from the hosted run; raw Nova output was not accessed.
- [Amazon Bedrock structured outputs](https://docs.aws.amazon.com/bedrock/latest/userguide/structured-output.html): supported JSON Schema patterns and object closure requirements.
- [Amazon Nova 2 tool use](https://docs.aws.amazon.com/nova/latest/nova2-userguide/using-tools.html): tool input schemas and constrained decoding.

## Work planned for the PR

- Close the proposal tool schema at the root so unexpected wrapper fields are not described as valid.
- Encode the exact `resource_id` and Terraform `name` patterns in the tool schema.
- Bump the generation contract prompt/schema version.
- Add regression assertions for the root closure and both patterns.
- Keep local Pydantic, provider-schema, policy, and execution checks authoritative.

## Acceptance criteria

- [x] Root tool schema rejects undeclared top-level proposal wrappers.
- [x] `resource_id` and `name` patterns match the typed contract exactly.
- [x] Existing dynamic Terraform `arguments` remain provider-validated and are not narrowed.
- [x] Focused tests, full verification, documentation checks, and diff checks pass.
- [x] No authorization, policy, provider, or execution safety gate is weakened.
- [x] No customer approval, apply, or destroy occurs.

## Acceptance status

Local implementation and validation are complete. Required PR CI, automated review, protected deployment, and a fresh hosted v71 plan remain pending.

## Tests / validation performed

- Reconciled PR #615 as merged and its v70 protected deployment as successful.
- Confirmed the existing admin session through read-only `/api/v1/me` without displaying credentials.
- Explicitly retried the confirmed failed v69 request once under v70. It failed before CodeBuild; safe feedback is recorded in `docs/test/test616.md`.
- `PYTHONPATH=apps/api/src /Users/adewale/Projects/davdeploy/.venv-pr399/bin/python -m pytest -q tests/test_terraform_generation.py tests/test_customer_plan_review.py tests/test_nova_plan_runs.py` — 208 passed.
- `GITHUB_PR_NUMBER=616 make verify PYTHON=/Users/adewale/Projects/davdeploy/.venv-pr399/bin/python VENV=/Users/adewale/Projects/davdeploy/.venv-pr399` — 2,235 passed; Ruff, Actions configuration, OpenAPI snapshot, and Compose syntax passed.
- `GITHUB_PR_NUMBER=616 python3 scripts/check_doc_conventions.py` and `git diff --check` — passed.
- Required PR CI and automated review: pending.

## Evidence files produced

- `docs/test/test616.md`

## Boundaries

No customer plan approval, AWS workload creation, apply, or destroy is in scope. The customer revision remains unapproved. Do not access raw model output, raw plan bytes, state, or credentials in logs.

## Follow-up work

After merge, deploy the exact reviewed source through the protected saved-plan release workflow. Then create one new same-content, unapproved review revision and request a v71 plan-only run. A valid saved plan must still pass actual-plan policy and cost evidence review. Stop at the customer approval decision point; never autoapprove.
