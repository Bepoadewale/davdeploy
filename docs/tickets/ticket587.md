# ticket587 — Prioritize API Gateway identifier output repair

PR: #587
Branch: `fix/nova-api-output-feedback-587`

## Problem / goal

The first fresh hosted v45 run failed during proposal validation on an
API-to-API typed reference: the proposal declared only an HTTPS endpoint output
but used an ARN-typed reference for an API Gateway `api_id` consumer. Existing
generic and API-specific feedback states the valid rule, yet Nova did not repair
the proposal. Make the exact correction the highest-priority instruction and
show a schema-compatible output/reference shape. Keep the provider-schema and
typed-contract checks authoritative.

## Current repo state

- Main and deployed source: `357d050e6871538c6b0fe8293a00bd851f5b851c`
  (PR #586); protected apply `46316808818` succeeded.
- Fresh submitted revision `3a2c228c-8ac9-4c8b-8b73-ced848ccae4d` has digest
  `fb7384977baea8ff63b83d19be71ff5e0fcd54d45b19466a4f79a9722779cd4e`, remains
  unapproved, and targets the verified same-account plan-only connection.
- Hosted v45 run `68630410-f76b-4b30-99bc-0ce855c919f0` failed before
  CodeBuild/Terraform with `unknown_reference_output`: API target, API consumer,
  reference type category `aws_arn`, declared output type category `https_url`.
  Its one bounded repair attempt is exhausted; do not retry it.
- No plan artifact, customer resources, approval, apply, or destroy resulted.
- Root checkout and protected untracked files are untouched. This PR uses an
  isolated worktree.

## Research / references used

- `apps/api/src/davdeploy/terraform_generation.py` contains the bounded
  `_API_GATEWAY_UNKNOWN_REFERENCE_OUTPUT_GUIDANCE` and the generation task.
- `apps/api/src/davdeploy/generated_provider_validation.py` checks outputs
  against the initialized, pinned AWS provider schema.
- `apps/api/src/davdeploy/generated_deployment_contract.py` requires every
  typed reference to match a declared output type.
- For API Gateway v2, consumer `api_id` arguments need the API resource's `id`
  output typed as `resource_name`; the HTTPS `api_endpoint` is a separate
  `https_url` output. Keep the provider-schema check authoritative.

## Work planned for the PR

- Put a concise API-to-API repair priority at the start of the Nova task when
  the sanitized feedback categories identify an API target and API consumer.
- Show the exact `id`/`resource_name` output and `api_id` reference fields; say
  to preserve the existing API resource ID and update every API consumer.
- Keep `api_endpoint` as a distinct URL output; do not substitute ARN, endpoint,
  or URL into `api_id`.
- Add tests for exact priority, valid shape, and fail-closed provider-schema
  validation. Bump prompt version and leave access policy/permissions unchanged.
- After merge and protected deployment, issue one fresh same-digest unapproved
  plan-only attempt; never retry the exhausted v45 run.

## Acceptance criteria

- [x] API-to-API mismatch feedback places the exact repair before general
  generation instructions.
- [x] The repair preserves target resource identity, uses `id` with
  `resource_name` for `api_id`, and keeps endpoint URL output separate.
- [x] Provider schema, typed-reference validation, plan policy, and IAM scope
  remain unchanged and fail closed.
- [x] Focused/full verification, docs conventions, and diff checks pass.
- [x] Required GitHub CI and automated review pass on implementation head
  `8143925cba42339d527dc82929c5a17928bb4218` (run `46318517628`, seven checks).
- [ ] Protected deployment is verified and a fresh unapproved plan-only result
  is recorded without customer approval or apply.

## Acceptance status

- [x] Implementation and focused validation complete.
- [x] Automated review found no code findings on `8143925c`.
- [x] Required GitHub CI passed all seven checks in run `46318517628`.
- [ ] Post-deployment hosted plan-only result recorded.

## Tests / validation performed

- `PYTHONPATH=apps/api/src /Users/adewale/Projects/davdeploy/.venv-pr399/bin/pytest tests/test_terraform_generation.py -q`: 98 passed.
- `GITHUB_PR_NUMBER=587 make verify PYTHON=/Users/adewale/Projects/davdeploy/.venv-pr399/bin/python VENV=/Users/adewale/Projects/davdeploy/.venv-pr399`: 2,142 passed; Ruff, Actions configuration, OpenAPI snapshot, and Compose syntax passed.
- `GITHUB_PR_NUMBER=587 python3 scripts/check_doc_conventions.py` and `git diff --check` passed.
- PR #587 run `46318517628` passed all seven required checks; automated review found no code findings on the implementation head.
- No local Compose stack, Terraform operation, customer approval, or workload
  apply is started for this PR.

## Evidence files produced

- `docs/test/test587.md` — PR validation and fresh hosted plan-only outcome.

## Boundaries

- Do not relax the provider schema, typed output/reference checks, IAM profile,
  policy, ownership, or approval contract.
- Do not retry v45 run `68630410-f76b-4b30-99bc-0ce855c919f0`.
- Do not approve or apply any customer plan; ask user after presenting a valid
  exact costed plan.
- Preserve all existing failed-run and audit evidence.

## Follow-up work

- If the new attempt fails on another safe category, preserve the evidence and
  address the earliest unambiguous blocker without broadening validators.
- After a valid exact costed plan, ask the user to approve that specific plan
  before any customer apply.
