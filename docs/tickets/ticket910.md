# ticket910: replan with the project's current settings when they changed

PR: #910
Branch: replan-rebinds-settings

## Problem / goal
In the live CLI certification, the health check path was set to `/home` after the plan request, then `davdeploy replan` was run. The replanned plan still probed `/healthz`, and the apply failed again (apply run 3a5c0b7d-3419-4403-a5cc-1c7a6392821f). A replan reuses its request unchanged, and settings are bound into the request. The page says "the next plan rolls them out", so a replan must use the settings as they are now.

## Current repo state
- `replan_generated_plan_run` starts a fresh request only when the request names older permission versions. Otherwise it requeues the same request.

## Research / references used
- `_requeue_generated_plan_run` ("a new runner attempt under its unchanged request") and `_bind_app_settings` (#900, #909).

## Work planned for the PR
- New `_binds_older_settings`: bind the project's settings now and compare them with the request's. A deploy replan whose settings changed is planned as a fresh request, as with older permissions. Teardowns are unaffected.

## Acceptance criteria
- After a settings change, a replan's request carries the new settings. Without a change, the request is reused.

## Acceptance status
Met in unit tests.

## Tests / validation performed
- `.venv/bin/python -m pytest -q tests -p no:cacheprovider`: 3363 passed.
- `make lint`: passed.

## Evidence files produced
- `tests/test_nova_lifecycle_updates.py::test_a_replan_after_the_settings_change_binds_the_new_settings`

## Boundaries
- The fresh plan needs its own review, preflight and approval, like every plan.

## Follow-up work
- None.
