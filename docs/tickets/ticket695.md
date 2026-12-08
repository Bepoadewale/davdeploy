# ticket695 — split GitHub App connection and workspace invitations out of ProductService

PR: https://github.com/Bepoadewale/davdeploy/pull/695
Branch: `refactor/product-service-github-invitations`

## Problem / goal

Continue the `ProductService` split begun in PR #687 (blog). GitHub App connection and workspace invitations are the next self-contained slices: each uses its own tables and adapter, and needs only one access check from the rest of the service.

## Current repo state

- `main` at `5e11da3`. `service.py` was 12,308 lines with 200 method definitions.

## Research / references used

- Local code: `service.py`, `main.py`, callers in `tests/test_product.py` and `tests/test_connection_experience.py`.

## Work planned for the PR

- New `github_app.py` with `GitHubAppService`: `connection_status`, `receive_webhook`, `repositories`, `branches`, `public_repository`, `assert_publishable`, and the two webhook helpers. Membership is checked through the `workspace_profile` callback, as before.
- New `workspace_invitations.py` with `WorkspaceInvitationService`: `invite`, `list_for_workspace`, `resend`, `cancel`, and the delivery and payload helpers. The administrator check is passed in; audit events use `record_audit`.
- `ProductService` exposes them as `service.github_app` and `service.invitations`. Callers in `main.py` and tests updated. Method bodies moved without logic changes.
- Repository connection, discovery and desired-state publication stay in `ProductService`, because they depend on project and plan state.
- Add both modules to the pyright gate.

## Acceptance criteria

- [x] Full suite, lint, the complexity ratchet, pyright and the OpenAPI snapshot pass.
- [x] `service.py` drops to 11,905 lines and 186 method definitions.
- [ ] PR-head CI passes.

## Acceptance status

- Met: verified locally.
- Pending: PR-head CI.

## Tests / validation performed

- `.venv/bin/python -m pytest -q` — 2411 passed. One API test's stub service was reshaped to expose `invitations.invite`.
- `make lint`, `.venv/bin/pyright`, `scripts/export_openapi.py` — passed; the OpenAPI snapshot is unchanged.

## Evidence files produced

- `docs/tickets/ticket695.md`

## Boundaries

No API, schema or behaviour change.

## Follow-up work

- Repository connection and discovery could follow once project lookup is shared.
