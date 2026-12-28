# ticket944: deploy on push with a standing approval for image and settings changes

PR: #944
Branch: deploy-on-push

## Problem / goal
A new commit needed four manual steps: package, plan, approve, apply. A GitHub push should package and plan the new commit. Plans that only replace the image or settings should apply under an administrator's standing approval; every other plan should wait for approval.

## Current repo state
- `/api/v1/github/webhooks` served the unconfigured GitHub App, behind the JWT `$default` route, so GitHub could not reach it.
- The control plane received only change counts from the plan runner, not each change's actions.

## Research / references used
- GitHub webhook deliveries: the `X-Hub-Signature-256` HMAC, and `X-GitHub-Event` / `X-GitHub-Delivery`.
- Existing lifecycle calls: `create_cloud_execution_run_for_revision` (with `source_commit`), `request_generated_plan_run` (with `pinned`), `approve_generated_plan_artifact`, `create_generated_plan_apply_run`.

## Work planned for the PR
- **Setting:** `PUT/GET/DELETE /api/v1/projects/{id}/push-deploy` (setting it needs an administrator). Each project has its own webhook URL and secret, kept in the control plane's secret store and shown once. `auto_apply` records the administrator's standing approval.
- **Webhook:** `POST /api/v1/push-webhooks/{hook_id}`, an unauthenticated, throttled API Gateway route. The project's own HMAC secret authenticates each delivery. It ignores other repositories, branches, tags and deleted branches, and records each delivery once.
- **Worker:** `run_next_push_deployment` moves each push from received, to packaging the exact commit, to planning, to deploying or waiting, to applied.
- **Standing approval:** it covers a plan only when the request equals the deployed one except for its build and settings, and every Terraform change is an image- or settings-carrying change. The plan runner now reports each change's address, type and actions. The control plane checks that list against the signed counts and stores it as `change_actions`.
- **Clients:** CLI `push-deploy`, `set-push-deploy` (saves the secret to a mode-600 file) and `disable-push-deploy`; matching MCP tools.
- Schema 42 (two tables) and 43 (`change_actions`).

## Acceptance criteria
- Only a signed delivery for the project's own webhook is accepted.
- A covered plan is approved under the standing approval and applied; any other plan waits, with its reason.
- An administrator who lost the role, turning the setting off, a later push, or a timeout each stop a push.

## Acceptance status
Met in tests. Live verification follows the deploy (see `docs/architecture/deploy-on-push.md`).

## Tests / validation performed
- `.venv/bin/python -m pytest -q tests -p no:cacheprovider`: all passed.
- `make lint`: passed.

## Evidence files produced
- `tests/test_push_deploy.py`
- `docs/architecture/deploy-on-push.md`

## Boundaries
- No AWS or GitHub calls in this PR's tests.

## Follow-up work
- The web app's panel for deploy on push.
- A live push on a deployed service.
