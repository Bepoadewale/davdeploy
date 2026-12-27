# ticket909: let a customer set the health check path their app answers

PR: #909
Branch: app-health-path

## Problem / goal
The live CLI certification deployed `Bepoadewale/go-app` with the container blueprint (apply run cafadc49-3793-4d3c-a668-58d3076d2dba). The apply failed with `APPLY_BUILD_FAILED`, though the tasks started and read their variables and secret. ECS reported: "(port 8080) is unhealthy … Health checks failed with these codes: [404]". The app serves `/home`, `/courses`, `/about` and `/contact`, with no `/healthz` and no `/`. The probe path came only from an image label, defaulting to `/healthz`. A customer's only fix was to edit their Dockerfile.

## Current repo state
- `container_image_archive._runtime_settings` reads `tech.davdeploy.health-path`, or `/healthz`.
- The settings binding (#900) carries variables and secret references only.

## Research / references used
- `aws ecs describe-services` events for `davdeploy-56da7759b8ec51155ff8` in 654654474502.
- go-app's `main.go` routes.

## Work planned for the PR
- An optional `health_path` in the project's settings: migration 41 adds the column, plus `PUT /api/v1/projects/{id}/app-settings/health-path`.
- The CLI `set-health-path` and the MCP `set_health_path`.
- It is bound into the next plan with the other settings, and `compile_blueprint` uses it in place of the image's path for the container, VM and Kubernetes blueprints.
- Settings without it serialise as before, so existing digests are unchanged.

## Acceptance criteria
- A set path is the service's health check path and its health assertion. Clearing it returns to the image's own. Invalid paths are refused.

## Acceptance status
Met in unit tests. Live: set `/home` for the certification project, replan and apply.

## Tests / validation performed
- `.venv/bin/python -m pytest -q tests -p no:cacheprovider`: 3362 passed.
- `make lint` and `make openapi-check`: passed.

## Evidence files produced
- `tests/test_app_settings.py` (health path tests) and `tests/test_cli_mcp_lifecycle.py::test_the_health_check_path_is_set_from_the_cli_and_mcp`.

## Boundaries
- No permission change. The path is validated: absolute, plain characters, 128 at most.

## Follow-up work
- Show and set the path in the web app's settings panel.
