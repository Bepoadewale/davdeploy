# ticket591 — Version the empty-resource prompt as v49

PR: #591
Branch: `fix/nova-prompt-version-49-591`

## Problem / goal

PR #590 deployed a new empty-resource repair prompt, but the generator's prompt
version constant still reported `terraform-nova2-contract-v48`. Correct the
version and all version-bound tests before collecting the next hosted result,
so telemetry identifies the exact prompt that ran.

## Current repo state

- Main and deployed source: PR #590 merge
  `7c95fdab0b4cf85af9d36497ad310c4891a6b88b`; protected apply `46332726422`
  passed with migrations, `/healthz` healthy, and six Lambda hashes matching
  the exact-merge release artifact.
- v48 run `ddeec950-c547-478e-8a37-f3f29104ccc0` failed with sanitized
  `too_short` / `resources` / `resource_count` after two attempts and one
  repair. It produced no plan artifact or customer resources.
- The deployed prompt contains PR #590's empty-resource guidance, but its
  telemetry version remains v48. No fresh v49 run has been queued.

## Research / references used

- `NOVA_TERRAFORM_PROMPT_VERSION` in
  `apps/api/src/davdeploy/terraform_generation.py` is recorded in generation
  diagnostics and token-usage telemetry.
- The focused generation, plan-run, and customer-plan-review tests pin that
  version. All affected expectations and filters must advance together.

## Work planned for the PR

- Change the prompt version to `terraform-nova2-contract-v49`.
- Update every version-pinned regression assertion and telemetry filter.
- Record the PR #590 deployment/version mismatch in test evidence.
- Deploy this exact change and make one fresh same-digest, unapproved v49
  plan-only attempt. Do not apply customer resources.

## Acceptance criteria

- [x] Prompt version is v49 and all relevant tests assert the same value.
- [x] Focused tests, full `make verify`, docs conventions, and diff checks pass.
- [ ] All seven GitHub checks and current-head review pass.
- [ ] PR merges and its exact control-plane SHA is protected-plan applied;
  health, migrations, and exact artifact/Lambda identity are verified.
- [ ] One fresh v49 plan-only attempt is recorded. It remains unapproved and
  unapplied; if a valid exact costed plan appears, present it to the user for
  their decision.

## Acceptance status

- [x] Implementation and local verification.
- [ ] CI and current-head review.
- [ ] Protected deployment and v49 hosted result.

## Validation / evidence

See `docs/test/test591.md`.

## Tests / validation performed

Focused generation/plan-run/review tests: 186 passed. Full `make verify`:
2,147 passed; Ruff, Actions configuration, OpenAPI, Compose syntax, docs
conventions, and diff checks passed.

## Evidence files produced

- `docs/test/test591.md`
- `docs/test/test590.md` (version correction follow-up)

## Boundaries

Do not retrieve or log raw Nova proposals, Terraform plan/state values,
credentials, or signed URLs. Do not alter customer approval, policy, resource
validation, or execution behavior. No customer apply or destroy is authorized
by this ticket.

## Follow-up work

Continue from the sanitized v49 outcome. A valid plan remains subject to the
user's decision before any customer apply. A failed plan leads to the next
bounded implementation package.
