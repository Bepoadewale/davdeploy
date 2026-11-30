# ticket589 — Give Nova actionable top-level resource-list feedback

PR: #589
Branch: `fix/nova-resource-list-feedback-589`

## Problem / goal

The deployed v47 hosted plan-only run failed before CodeBuild with only safe
feedback `code=invalid`, `field=resources`, and generic contract guidance. Add
bounded, value-free guidance for the top-level resource list and expose safe
length errors accurately. Preserve the typed proposal contract, provider schema,
graph checks, policy, and plan access.

## Current repo state

- Main and deployed source: PR #588 merge
  `570a132e668ae6d200d21c801a97ea141315101e`; protected apply
  `46324375735` passed, migrations completed, `/healthz` is healthy, and six
  Lambda code hashes match the exact-SHA release artifact.
- Fresh submitted review revision
  `131b0777-92f9-4089-b1b6-72c80d86a678` retains digest
  `fb7384977baea8ff63b83d19be71ff5e0fcd54d45b19466a4f79a9722779cd4e`, is
  unapproved, and targets `654654474502` / `us-east-1`.
- Single v47 run `14c518db-f5c0-48d4-bc55-9e22bccb50d3` failed before
  CodeBuild/Terraform after two attempts/one repair. Safe diagnostics contain
  only `invalid` at `resources` and generic typed-contract guidance; 18,087
  input tokens, 1,852 output tokens, 10,252 ms, estimated cost unavailable. No
  artifact, plan, approval, apply, destroy, or customer resources resulted. Do
  not retry v47.
- The prior v46 expression and misplaced-secret diagnostics did not recur.
  However, no valid hosted plan has yet been produced.

## Research / references used

- `apps/api/src/davdeploy/terraform_generation.py` sanitizes Pydantic errors
  through an allowlist and fixed field-path guidance.
- `GeneratedDeploymentProposal.resources` is a strict tuple of 1–200 typed
  resource objects. Each resource requires `resource_id`, `resource_type`,
  `name`, `arguments`, and `rationale`; `depends_on` and `outputs` are optional.
- Unknown error details must remain private. The repair feedback should describe
  the safe top-level shape and supported list bounds without echoing proposal
  content or weakening validation.

## Work planned for the PR

- Add safe `resources` list-shape guidance for generic canonical errors.
- Map Pydantic list length errors to safe codes/issues and fixed guidance.
- Add regression tests for malformed list feedback and strict size bounds.
- Update `test588.md` / `ticket588.md` with the deployed v47 outcome.

## Acceptance criteria

- [x] Top-level `resources` errors receive fixed, actionable guidance that
  preserves the required graph and customer requirements.
- [x] Resource list length failures expose only safe codes and the 1–200 bound.
- [x] Validators, provider schema checks, plan-access policy, and approvals are
  unchanged and fail closed.
- [x] Focused tests, full `make verify`, and local lint/configuration/OpenAPI/
  Compose checks pass; final-head GitHub CI and automated review remain pending.
- [ ] After merge/deployment, one fresh unapproved v48 plan-only run is
  recorded. No customer apply occurs without the user's decision on the exact
  costed plan.

## Acceptance status

- [x] Implementation commit `55d23e4c`, 103 focused tests, full verification,
  docs conventions, and diff checks.
- [ ] GitHub CI and automated review on the review-fix head. Initial run
  `46326201349` passed seven checks; automated review found that the exception
  sanitizer dropped safe resource-count codes. The constructor now accepts
  them only for `field=resources` with the fixed count issue/guidance.
- [ ] Protected deployment and hosted v48 result.

## Validation / evidence

See `docs/test/test589.md` and the updated `docs/test/test588.md`.

## Tests / validation performed

Focused generation suite: 103 passed. Full `make verify`: 2,147 passed; Ruff,
Actions configuration, OpenAPI snapshot, and Compose syntax passed. Docs
conventions and diff checks passed.

## Evidence files produced

- `docs/test/test589.md`
- `docs/test/test588.md` (v47 deployment result follow-up)

## Boundaries

Do not retrieve or log raw Nova proposals, Terraform state/plan values,
credentials, or signed URLs. Do not broaden resource support or policy. Do not
approve or apply customer infrastructure.

## Follow-up work

After deployment, queue one fresh same-digest v48 plan-only request. If it
returns a valid exact costed plan, show the user the safe summary and await
their plan decision. Otherwise continue with the next bounded diagnostic.
