# ticket780: run views say whether they deploy or tear down, and connections offer the deploy-role setup

PR: https://github.com/Bepoadewale/davdeploy/pull/780
Branch: `feat/ui-run-mode-fields`

## Problem / goal

The customer UI (`davdeploy-frontend`) is being brought up to date with the
hosted plan, preflight, approve, apply and destroy flow. Two facts it needs are
not in the API responses:

1. Whether a plan request, its artifact and its apply run deploy or tear down.
   The mode is bound into the plan request (`request_document.plan_mode`, #769
   and #779) but no view returns it, so a running teardown is indistinguishable
   from a running deploy.
2. When the guarded deploy-role (`access_mode: nova-apply`) setup can be offered.
   The plan role has `plan_role_setup_available`; the apply role has no hint.

## Current repo state

- `_generated_plan_run_payload`, `_generated_plan_apply_run_payload` and
  `generated_plan_artifact_detail` omit the mode.
- `aws_quick_create_setup(..., "nova-apply")` requires a verified
  discovery-only connection whose exact plan role is `PROFILE_VERIFIED`, the
  setup flag, broker role and template URL. The connection list does not say
  whether those hold.

## Research / references used

- `service._bind_plan_mode` and `nova_plan_codebuild._bound_plan_mode` (#769, #779).
- `service._artifact_source_run` (#772): an artifact or apply run records the
  request id or, after a retry, the runner id.
- `service._nova_apply_role_quick_create_setup` preconditions.

## Work planned for the PR

- Add `plan_mode` and `destroys_apply_run_id` to the plan-run view.
- Add `plan_mode` to the apply-run view (detail and history, one batched lookup
  of source requests by id or runner id) and to the artifact detail.
- Add `apply_role_setup_available` to the connection list, mirroring the setup
  call's preconditions. It is a display hint only.

## Acceptance criteria

- [x] Plan-run views return `plan_mode` (`apply`/`destroy`) and the reversed apply id for a destroy.
- [x] Apply-run detail and history return the mode of their plan request, including a retried request.
- [x] Artifact detail returns the mode.
- [x] The connection list returns `apply_role_setup_available`, true only when the setup call's preconditions hold.
- [x] OpenAPI snapshot unchanged (responses are untyped dicts).

## Acceptance status

All criteria met; see validation.

## Tests / validation performed

- `tests/test_nova_plan_runs.py::test_run_views_say_whether_a_request_deploys_or_tears_down`
- `tests/test_connection_experience.py::test_apply_role_setup_availability_requires_a_verified_plan_role`
- Exact-field projections in the two history tests now include the new fields.
- Full suite: 2,731 passed. `make lint`, `pyright` (0 errors) and `make openapi-check` pass.

## Evidence files produced

None; this is a read-only view change covered by unit tests.

## Boundaries

- No authorization, state transition or execution change. The hint does not
  grant anything; the setup call repeats every check.
- The apply role is verified per plan by the permission preflight; the hint
  cannot say whether the role is installed.

## Follow-up work

- Frontend PRs consume these fields (deploy-role setup, plan/preflight/approve/apply, teardown).
