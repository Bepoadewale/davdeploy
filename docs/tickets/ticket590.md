# ticket590 — Give Nova a precise correction for an empty resource list

PR: #590
Branch: `fix/nova-empty-resource-feedback-590`

## Problem / goal

The deployed v48 hosted plan-only run returned `too_short` for the top-level
`resources` field after its single repair. Give Nova fixed, value-free guidance
that states the list was empty and requires a complete graph with at least one
real supported resource. Preserve every customer requirement, reject dummy
resources, and keep all contract, schema, graph, policy, and execution checks
unchanged.

## Current repo state

- Main and deployed source: PR #589 merge
  `34f1f69146922017624c802ce439e0c34a9bb9bc`; protected apply `46328942657`
  passed, migrations completed, `/healthz` is healthy, and all six Lambda
  packages match the exact-merge release ZIP.
- Fresh revision `88484012-9be4-499b-9360-4531203105a6` retained the source
  digest, targets account `654654474502` / `us-east-1`, and is submitted,
  unapproved, and `UNEXECUTED_APPROVAL_ONLY`.
- One v48 run `ddeec950-c547-478e-8a37-f3f29104ccc0` failed before
  CodeBuild/Terraform after two attempts/one repair. Sanitized feedback is
  `too_short`, `resources`, `resource_count`, with fixed 1–200 guidance; 18,197
  input tokens and 1,449 output tokens. Cost was not returned. No artifact,
  plan, approval, apply, destroy, or customer resources resulted. Do not retry
  v48.
- There are no active generated-plan runs in the synthetic validation project.
- PR #590 has merged as `7c95fdab0b4cf85af9d36497ad310c4891a6b88b` and
  deployed successfully. The follow-up v49 attempt is held because the prompt
  version constant still reports v48; PR #591 corrects that telemetry label.

## Research / references used

- `GeneratedDeploymentProposal.resources` is a strict tuple of 1–200 typed
  resource objects. An empty list is not a valid “unsupported” response.
- `NovaTerraformGenerationFailed` passes model feedback through an exact
  allowlist. The new empty-list guidance must survive only for
  `code=too_short`, `field=resources`, and `issue=resource_count`.
- The prompt and validation layer must not add placeholder resources or
  silently omit the customer's workload requirements.

## Work planned for the PR

- Add a dedicated fixed correction for `resources` with `too_short`.
- Put the correction in the repair task and preserve it through the exception
  sanitizer with exact code/field/issue/guidance matching.
- Add negative and positive tests, including rejection of the empty-list
  guidance on other fields and codes.
- Record v48 deployed failure and follow-up in the PR #589 ticket/evidence.

## Acceptance criteria

- [x] `too_short` at `resources` says the prior list was empty and requires at
  least one real supported resource contributing to requested behavior.
- [x] Repair guidance prohibits empty lists, placeholders, and dropping hard
  requirements without exposing proposal values.
- [x] The exact guidance survives `NovaTerraformGenerationFailed`; the wrong
  field/code/guidance combinations are rejected.
- [x] Provider schema, graph, policy, authorization, and execution checks are
  unchanged.
- [x] Focused tests, full `make verify`, docs conventions, and diff checks
  pass. GitHub checks and current-head review remain pending.
- [ ] After the prompt-version correction is merged and deployed, one fresh
  unapproved v49 plan-only result is recorded. No customer plan decision or
  apply is made without presenting the exact costed plan to the user.

## Acceptance status

- [x] Implementation and local verification.
- [ ] CI and current-head review.
- [x] PR #590 protected deployment completed. The v49 hosted run remains
  pending the version correction in PR #591.

## Validation / evidence

See `docs/test/test590.md`.

## Tests / validation performed

Focused generation suite: 103 passed. Full `make verify`: 2,147 passed; Ruff,
Actions configuration, OpenAPI snapshot, and Compose syntax passed. Docs
conventions and `git diff --check` passed.

## Evidence files produced

- `docs/test/test590.md`
- `docs/test/test589.md` (v48 deployed failure follow-up)
- `docs/tickets/ticket589.md` (PR #589 completion follow-up)

## Boundaries

Do not retrieve or log raw Nova proposals, Terraform plan/state values,
credentials, or signed URLs. Do not weaken policy, broaden resource support,
create customer workloads, or approve/apply a customer plan.

## Follow-up work

After deployment, submit one fresh same-digest unapproved v49 review revision
and queue one plan-only run. If it produces a valid costed plan, inspect its
safe summary and ask the user for their decision before any application. If it
fails, use only bounded diagnostics for the next implementation package.
