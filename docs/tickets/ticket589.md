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

- At PR #589 start, main and deployed source was PR #588 merge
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
- Current main and deployed source: PR #589 merge
  `34f1f69146922017624c802ce439e0c34a9bb9bc`; protected apply
  `46328942657` completed with migrations and healthy API.
- The fresh v48 run failed with `too_short` at `resources` after one repair.
  PR #590 adds distinct empty-list guidance; no plan or customer resources
  were produced.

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
- [x] After merge/deployment, one fresh unapproved v48 plan-only run is
  recorded. It failed safely on an empty resource list; no customer apply
  occurred.

## Acceptance status

- [x] Implementation commit `55d23e4c`, 103 focused tests, full verification,
  docs conventions, and diff checks.
- [x] Final-head GitHub CI run `46326891583` passed all seven checks; current
  head `382b01b` received a fresh automated review with no findings. The
  earlier `too_long`/`too_short` sanitizer finding was fixed and tested.
- [x] PR #589 merged as `34f1f69146922017624c802ce439e0c34a9bb9bc`, deployed
  with protected apply `46328942657`, and followed by one fresh v48 plan-only
  run. The run failed before CodeBuild with `too_short` at `resources`.

## Validation / evidence

See `docs/test/test589.md` and the updated `docs/test/test588.md` for v47;
PR #590 records the deployed v48 result and its follow-up repair.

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

The fresh v48 request returned an empty-resource diagnostic after one repair.
PR #590 adds a specific, value-free correction and regression coverage. Do not
retry v48. Continue with v49 after PR #590 is merged and deployed; if it yields
a valid exact costed plan, show the safe summary and wait for the user's
decision before any apply.
