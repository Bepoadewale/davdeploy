# ticket617 — bounded Nova proposal-envelope normalization

PR: #617
Branch: `fix/nova-envelope-feedback-617`

## Problem / goal

The first fresh hosted v71 plan-only run failed proposal validation before CodeBuild. Sanitized feedback reports `extra_forbidden` at `proposal`, consistent with an envelope that remains after the deployed adapter's one-layer unwrap, and a typed secret reference in an unsupported Lambda argument (`lambda_other_argument`). Raw model output was not retained, so the exact envelope depth and misplaced argument are unknown.

Add bounded normalization for repeated exact single-key proposal envelopes and make the secret repair explicitly remove every model-authored secret reference from Lambda arguments. Preserve rejection of wrappers with extra fields, misplaced references after repair, and all existing strict validators.

## Current repo state

Backend `origin/main` is `a81cbbb05e270e9bda845d8e3196ac5a38ad317d` (PR #616). Hosted run `308fb6a0-3be5-4eef-962b-5ebedf95b570` is terminal `FAILED` with prompt v71, two attempts and one repair, no artifact, and no CodeBuild plan. Its source review revision remains submitted, unapproved, and `UNEXECUTED_APPROVAL_ONLY`.

## Research / references used

- `apps/api/src/davdeploy/terraform_generation.py` and `tests/test_terraform_generation.py`.
- Sanitized generation diagnostics from hosted run `308fb6a0-3be5-4eef-962b-5ebedf95b570`; no raw response accessed.
- [Amazon Bedrock structured outputs](https://docs.aws.amazon.com/bedrock/latest/userguide/structured-output.html) and [Amazon Nova structured output guidance](https://docs.aws.amazon.com/nova/latest/userguide/prompting-structured-output.html).

## Work planned for the PR

- Unwrap at most three nested objects whose sole key is `proposal` and whose value is an object.
- Keep any envelope with extra keys untouched so strict typed validation rejects it.
- Bump the Nova proposal prompt version and clarify that the designated Lambda arguments must contain no model-authored `secret_reference`; the top-level binding is the only model-authored description and trusted normalization creates fixed references.
- Add regression coverage for nested, excessive-depth, and extra-key wrappers and for the updated prompt contract.
- Keep typed proposal, provider-schema, security, policy, and execution validation unchanged.

## Acceptance criteria

- [x] Only up to three exact single-key proposal envelopes are normalized.
- [x] Extra-key envelopes and excessive nesting remain rejected by strict validation.
- [x] Secret feedback explicitly rejects secret references anywhere in Lambda arguments and preserves the top-level binding path.
- [x] Focused tests, full verification, docs conventions, and diff checks pass.
- [ ] Required GitHub checks and automated review pass on the final PR head.
- [x] No customer plan approval, apply, or destroy occurs.

## Acceptance status

Implementation and local verification are complete; CI and automated review remain pending. No hosted v72 run will be queued until this PR is merged and its exact release is verified.

## Tests / validation performed

- Reconciled backend main, AWS identity, and Terraform run registry from the session checkpoint.
- Verified the existing CLI workspace-administrator session using the supported token resolver.
- Read only the allowlisted safe fields for hosted run `308fb6a0-3be5-4eef-962b-5ebedf95b570`; the observed secret location category is `lambda_other_argument`.
- `PYTHONPATH=apps/api/src /Users/adewale/Projects/davdeploy/.venv/bin/python -m pytest -q tests/test_terraform_generation.py tests/test_customer_plan_review.py tests/test_nova_plan_runs.py` — 208 passed.
- `make verify PY=/Users/adewale/Projects/davdeploy/.venv/bin/python VENV=/Users/adewale/Projects/davdeploy/.venv` — 2,235 passed; Ruff, Actions configuration, OpenAPI snapshot, and Compose syntax passed.
- `GITHUB_PR_NUMBER=617 python3 scripts/check_doc_conventions.py` — passed.
- `git diff --check` — passed.
- Required PR CI and automated review remain pending.

## Evidence files produced

- `docs/test/test617.md`

## Boundaries

No raw Nova response, customer state, saved-plan bytes, credentials, or signed URLs will be retrieved or recorded. No workload approval, apply, or destroy is in scope. A valid costed and policy-checked saved plan remains unproven.

## Follow-up work

After clean PR review and merge, deploy the exact reviewed backend commit through the protected saved-plan workflow, verify migrations, health, and package identity, then queue at most one fresh v72 plan-only run on a same-content unapproved review revision. Stop at customer plan approval; do not apply or destroy the workload.
