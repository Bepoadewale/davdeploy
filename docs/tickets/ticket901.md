# ticket901: the settings page can name the one stack update

PR: #901
Branch: app-settings-role-update

## Problem / goal
#900 answered a secret save on an outdated deploy role with HTTP 409 and an object `detail`. The frontend's API client reads `detail` as text, so the page could not show the stack to update.

## Current repo state
- `PUT /api/v1/projects/{id}/app-settings/secrets/{name}` returns `{"detail": {"code", "message", "role_update"}}` on `AppSettingsRoleUpdateRequired`.

## Research / references used
- `src/api/client.ts` in the frontend: `message = error.detail ?? error.message`.
- `SpendLimitPanel`, which takes `role_update` from its own GET.

## Work planned for the PR
- The 409 `detail` is text, starting `role_update_required:`.
- `GET .../app-settings` adds `role_update`: the one stack update for the project's target connection (or null).

## Acceptance criteria
- The refusal is text, and the settings GET names the stack update.

## Acceptance status
Implemented and tested.

## Tests / validation performed
- `.venv/bin/python -m pytest -q tests -p no:cacheprovider`: 3330 passed. `make lint`, `make openapi-check`: passed.

## Evidence files produced
- `tests/test_app_settings.py::test_the_settings_page_can_name_the_stack_update_and_the_refusal_is_plain_text`

## Boundaries
- No change to what is stored or to any plan.

## Follow-up work
- Deploy with #900, then certify live (ticket900).
