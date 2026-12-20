# ticket618 — strict Nova proposal-envelope reconciliation

PR: #618
Branch: `fix/nova-duplicate-envelope-618`

## Problem / goal

The fresh deployed v72 plan-only run failed proposal validation with `extra_forbidden` at `proposal` after the v71 repeated-exact-envelope change. The sanitized diagnostic does not expose model output or the full envelope shape. Add a lossless adapter only for an outer `proposal` object whose other top-level fields exactly duplicate fields and values in the inner proposal. Preserve strict rejection of any mismatched or extra field.

## Current repo state

Backend `origin/main` is `4800da860250f2f2f21b609899c9ed022068cce6` (PR #617). Hosted run `e3a45c2d-1078-4dad-b629-38641fc29e77` is terminal `FAILED` with prompt v72, two attempts and one repair, no artifact, and no CodeBuild plan. Its source review revision remains submitted, unapproved, and `UNEXECUTED_APPROVAL_ONLY`.

## Research / references used

- `apps/api/src/davdeploy/terraform_generation.py` and `tests/test_terraform_generation.py`.
- Sanitized generation diagnostics from hosted run `e3a45c2d-1078-4dad-b629-38641fc29e77`; no raw response accessed.
- [Amazon Bedrock structured outputs](https://docs.aws.amazon.com/bedrock/latest/userguide/structured-output.html) and [Amazon Nova structured output guidance](https://docs.aws.amazon.com/nova/latest/userguide/prompting-structured-output.html).

## Work planned for the PR

- Extend the bounded proposal unwrapping step to accept an envelope with sibling fields only when each sibling key and value exactly matches the inner proposal.
- Keep all non-matching, unknown, or excessive-depth envelope shapes untouched so strict typed validation rejects them.
- Bump the prompt version and test exact duplicate, mismatched duplicate, unknown sibling, nesting limit, and normal direct output behavior.
- Keep local typed proposal, provider-schema, security, policy, and execution checks authoritative.

## Acceptance criteria

- [x] Only bounded proposal envelopes with exact duplicate sibling fields are normalized.
- [x] Mismatched siblings, extra fields, and excessive nesting remain rejected by strict validation.
- [x] Prompt version identifies the updated compatibility contract.
- [x] Focused tests, full verification, docs conventions, and diff checks pass.
- [ ] Required GitHub checks and automated review pass on the final PR head.
- [x] No customer plan approval, apply, or destroy occurs.

## Acceptance status

Implementation and local verification are complete. The bootstrap CI failure was limited to the incomplete placeholder ticket; after completing the ticket and test record, both implementation and evidence heads passed all seven jobs. This final note update still needs CI and automated review. No hosted v73 run will be queued until this PR is merged and its exact release is verified.

## Tests / validation performed

- Reconciled backend main, protected Terraform deployment, and authenticated CLI session.
- Confirmed source review revision state remains `SUBMITTED`, `decision=null`, `UNEXECUTED_APPROVAL_ONLY`; project has no active generated-plan runs.
- Queried only safe status and allowlisted diagnostics for hosted v72 run `e3a45c2d-1078-4dad-b629-38641fc29e77`; feedback contains only `extra_forbidden` at `proposal`.
- `PYTHONPATH=apps/api/src /Users/adewale/Projects/davdeploy/.venv/bin/python -m pytest -q tests/test_terraform_generation.py tests/test_customer_plan_review.py tests/test_nova_plan_runs.py` — 208 passed.
- `make verify PY=/Users/adewale/Projects/davdeploy/.venv/bin/python VENV=/Users/adewale/Projects/davdeploy/.venv` — 2,235 passed; Ruff, Actions configuration, OpenAPI snapshot, and Compose syntax passed.
- `GITHUB_PR_NUMBER=618 python3 scripts/check_doc_conventions.py` — passed.
- `git diff --check` — passed.
- Bootstrap CI run `46601541356` failed only `docs-conventions` because the initial placeholder ticket lacked required sections; the ticket and test evidence were completed before implementation.
- Implementation-head CI run `46601879999` and evidence-head CI run `46602590118` each passed all seven checks.
- This final note update is docs-only; its final-head checks and automated review remain pending.

## Evidence files produced

- `docs/test/test618.md`

## Boundaries

No raw Nova response, customer state, saved-plan bytes, credentials, or signed URLs will be retrieved or recorded. No workload approval, apply, or destroy is in scope. A valid costed and policy-checked saved plan remains unproven.

## Follow-up work

After clean PR review and merge, deploy the exact reviewed backend commit through the protected saved-plan workflow, verify migrations, health, and package identity, then queue at most one fresh v73 plan-only run on a same-content unapproved review revision. Stop at customer plan approval; do not apply or destroy the workload.
