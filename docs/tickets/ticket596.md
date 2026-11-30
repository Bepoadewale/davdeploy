# ticket596 — Preserve safe field-specific plan-access feedback

PR: #596
Branch: `fix/nova-plan-access-feedback-sanitizer-596`

## Problem / goal

Hosted v53 Nova planning failed with `plan_access_profile_mismatch`, but the
safe run record contained no validation feedback. The generator can replace
generic plan-access guidance with exact fixed guidance for selected resource
and argument pairs, while the terminal feedback sanitizer allowlists only the
generic plan-access guidance values. Preserve this bounded fixed guidance in
terminal diagnostics so Nova and operators receive actionable, safe feedback.

## Current repo state

- Main/deployed source is PR #595 merge
  `93221352a7d89511744cc8f54d96a0fa20ceb6c9`. Protected apply `46367543904`
  succeeded; migrations and health passed; all six Lambda packages match the
  exact merged-SHA artifact.
- Fresh unapproved revision `99425e2b-2f2d-47ae-aa67-26b6d2fb66d8` retained
  digest `fd5fe3df754750cbb62ab06c4d41c125d0aa3c12bb7304917f5ed3905f272d14`.
  Hosted v53 run `a691c986-0425-446e-957a-6d0f401666c2` failed before
  CodeBuild/Terraform with `NOVA_GENERATION_FAILED` / internal failure category
  `plan_access_profile_mismatch`, two attempts, 18,453 input tokens, 3,397
  output tokens, 15,044 ms, estimated cost unavailable. Its validation-feedback
  list was empty, so the exact rejected field is not retained. No artifact,
  plan, approval, apply, or customer resources were created.
- The source architecture still omits required private storage, relational
  data, and asynchronous work and uses fixture pricing. These remain separate
  acceptance gaps.

## Research / references used

- `_PLAN_ACCESS_FIELD_GUIDANCE` contains fixed `aws_iam_role.name` repair text.
- `NovaTerraformGenerationFailed.__init__` preserves only guidance in
  `_ALLOWED_FEEDBACK_GUIDANCE`; that collection includes generic plan-access
  guidance but not `_PLAN_ACCESS_FIELD_GUIDANCE.values()`.
- The generation failure code can therefore identify a plan-access rejection
  while the persisted validation feedback is empty.

## Work planned for the PR

- Add the finite field-specific plan-access guidance values to the existing
  safe allowlist; do not allow model-generated text or resource values.
- Add a regression test for exhausted `aws_iam_role.name` access feedback that
  verifies the terminal safe diagnostic retains the fixed resource type,
  argument category, and guidance without customer-controlled values.
- Advance prompt telemetry to v54 and preserve all plan-access, authorization,
  schema, and execution boundaries.
- After protected deployment, submit one fresh unapproved v54 plan-only
  revision. Never approve or apply a customer plan in this PR.

## Acceptance criteria

- [x] Terminal diagnostics retain fixed field-specific guidance from the
  allowlist without exposing raw proposal values.
- [x] Generic fallback and unsupported resource feedback remain unchanged.
- [x] Focused tests, full `make verify`, docs conventions, and diff checks pass.
- [x] Implementation commit `ed152260` passes all seven PR CI checks and
  automated review reports no major findings.
- [ ] Exact merged-SHA deployment is verified; one fresh unapproved hosted
  v54 plan-only result is recorded.
- [ ] No customer workload is approved, applied, or certified by this package.

## Boundaries

No local Compose stack. No control-plane mutation outside the protected
release workflow. No customer approval, apply, or destroy. Preserve audit
records and protected local files.

## Acceptance status

- [x] Implementation and local validation complete.
- [ ] Final-head CI and review pass.
- [ ] Protected deployment and exact release identity verified.
- [ ] Fresh hosted v54 plan-only result recorded.

## Tests / validation performed

- Focused generation/run/review suites: 191 passed, one existing Starlette
  deprecation warning.
- Full `make verify`: 2,172 passed; Ruff, Actions configuration, OpenAPI
  snapshot, and Compose configuration passed. No Compose services were
  started.
- Documentation conventions and `git diff --check`: passed.
- Implementation commit `ed152260775cdae1cd6b58a0cb2ceb576955a699` passed all
  seven checks in CI run `46372363386`; automated review found no issues.

## Evidence files produced

- `docs/tickets/ticket596.md` (this scope and acceptance record).
- Hosted v53 safe failure record is in the private local goal ledger.

## Follow-up work

- Continue to a valid required composed plan, then prove the hosted generic
  application lifecycle before GPU scenario certification.
