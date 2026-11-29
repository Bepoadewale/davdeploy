# ticket583 — Make Nova plan-access repair feedback actionable

PR: #583
Branch: `fix/nova-plan-access-field-feedback-583`

## Problem / goal

The deployed v41 hosted plan-only request failed after Nova generated a
schema-valid proposal. The fixed access-profile validator correctly rejected
an unsafe resource scope, but its bounded feedback identified only the broad
`unsafe_resource_scope` category. Nova had no indication which supported
resource type and identifier field needed correction. Add safe, allowlisted
resource-type and field labels to the bounded repair loop so a later attempt
can correct that location without exposing generated IDs or values, weakening
customer requirements, changing the fixed read-only profile, or bypassing
validation.

## Current repo state

- Main and the hosted control plane are at merged PR #582 SHA
  `8e06e7ca8caf96a64da4e099ceaa5fb4d793a962`.
- Protected plan run `46261277886` completed with 0 adds, 8 updates, and 0
  destroys. Its only IAM policy resource difference replaced the prior release
  ZIP ARN with the exact #582 release ZIP ARN; the action list and conditions
  were unchanged.
- Protected apply `46262117630` succeeded for the exact saved plan. Database
  migrations completed, `/healthz` returned HTTP 200, and all six control-plane
  Lambda functions are `Active` with successful last updates and the same
  deployed code hash.
- Fresh review revision `4785536b-bfd8-45c7-994c-c68db05c628a` is submitted,
  retains source digest
  `fb7384977baea8ff63b83d19be71ff5e0fcd54d45b19466a4f79a9722779cd4e`, and
  has no decision. Hosted v41 run `a21e51e0-2de3-4b92-bfc0-d5966eb3501a`
  failed with `plan_access_profile_mismatch` / `unsafe_resource_scope` after
  two attempts. It produced no plan artifact or Terraform plan.
- The protected root checkout remains untouched. Implementation is isolated
  in this worktree. Draft PR #519 is independent and remains untouched.

## Research / references used

- The deployed generator already bounds semantic repair and applies a fixed
  feedback allowlist. Its plan-access callback currently returns only a broad
  failure code for unsafe scope/reference cases.
- `build_nova_plan_access_policy` derives exact read-only resource scopes from
  trusted account/region plus literal identifiers or valid typed references.
  This PR adds feedback metadata only; it does not alter those policy rules.
- The v41 failure diagnostics contained no field-level target. The proposal
  and raw values are intentionally unavailable to the API caller and are not
  needed for this correction.
- Provider/schema validation, tenant binding, approval, and exact-plan
  execution remain independent enforcement gates.

## Work planned for the PR

- Carry only the fixed validated AWS resource-type label and allowlisted
  argument-field label through deterministic plan-access failures.
- Pass those labels through the bounded generation repair and safe failure
  diagnostics. Never include resource IDs, output names, argument values, or
  arbitrary field paths.
- Update the prompt guidance and version to v42.
- Add regressions for useful field-level repair, unsafe-label removal, and
  value redaction. Keep the access policy, schema checks, approval boundary,
  and runner behavior unchanged.
- Automated review found that a bad role path could be attributed to a
  preceding IAM attachment instead of its referenced role. The follow-up
  regression places the attachment before the role and checks the safe label.
- Updated review also found that a bad referenced IAM policy path could be
  attributed to the attachment. The follow-up reports the policy path and
  covers attachment-before-policy ordering.
- A third review pass found that a valid reference to a role with only
  `name_prefix` could mislabel the target name error as an attachment
  reference error. The validator now reports the target role name field.

## Acceptance criteria

- [x] A plan-access failure identifies only a supported resource type and
  allowlisted argument field when available.
- [x] Untrusted labels and all generated identifiers/values are absent from
  model feedback and persisted diagnostics.
- [x] The prompt uses field-level feedback for bounded repair and preserves
  customer requirements.
- [x] The fixed permission profile, provider validation, policy, approval, and
  execution boundaries do not change.
- [x] Focused tests and full `make verify` pass.
- [x] Documentation convention checks pass.
- [x] Implementation-head CI run `46267201693` passed all seven checks,
  including hosted `local-e2e`.
- [x] Automated review's role path, policy path, and referenced role-name
  attribution findings are fixed and covered by regressions.
- [x] Final code-head CI run `46269959397` passed all seven checks; automated
  review of `d2f91854` found no remaining issues.
- [ ] Final evidence-head CI passes.
- [ ] After merge/deployment, one same-digest v42 plan-only result is recorded.
  Customer approval and workload apply remain separate gates.

## Acceptance status

- [x] The access validator returns only the supported resource type and
  allowlisted identifier field needed for repair.
- [x] The bounded model feedback retains valid labels and drops fabricated
  labels without exposing identifiers or values.
- [x] Prompt version v42 and repair instructions use the field-level labels.
- [x] Fixed access policy, validation, approval, and execution boundaries are
  unchanged.
- [x] Focused suites and full `make verify` pass locally, including the
  attachment-before-role/policy and invalid referenced-role-name regressions.
- [x] Documentation checks, implementation-head CI, and final code-head CI
  pass; automated review of `d2f91854` reports no findings.
- [ ] Evidence-head CI passes.
- [ ] A fresh hosted v42 plan-only run succeeds or returns actionable failure
  evidence; customer approval/apply remain separate.

## Tests / validation performed

- Focused regression suites before review correction: 209 passed across plan access, generation,
  generated-plan runs, and customer plan review.
- Targeted field-level feedback regressions: 7 passed, including IAM
  attachment-before-role/policy and referenced-role-name attribution.
- Full `make verify` after the three review corrections: 2,139 tests, Ruff, Actions configuration, OpenAPI
  snapshot, and Compose syntax passed. No local Compose stack was started.
- Documentation conventions passed. Implementation-head run `46267201693`
  and final code-head run `46269959397` each passed all seven checks,
  including hosted `local-e2e`.
- Automated review of `d2f91854` completed with no findings. The evidence-head
  CI run remains pending.

## Evidence files produced

- `docs/test/test583.md`

## Boundaries

- Do not retry v41; use a fresh run after the v42 release is deployed.
- Do not change the source digest or remove required API, private storage,
  relational reads/writes, asynchronous processing, or health checks.
- Do not widen the plan-access allowlist or IAM permissions, or bypass the
  strict proposal, provider, policy, or saved-plan validators.
- Do not approve or apply a customer workload in this PR. Ask the user to
  approve the exact plan only if a valid costed plan is produced.
- Do not start local Compose or a local clean-room stack; GitHub-hosted
  `local-e2e` is the integration gate.
- Preserve protected root files and unrelated worktrees.

## Follow-up work

- Merge and deploy v42 through the PR and protected exact-saved-plan workflow.
- Submit one new same-digest plan-only run; do not retry v41.
- If the result is a valid costed plan, present that exact plan and its risks
  for the user's approval before any workload execution.
