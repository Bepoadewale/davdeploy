# ticket681 — make local fixture login and tokens explicit opt-in

PR: https://github.com/Bepoadewale/davdeploy/pull/681
Branch: `security/local-login-opt-in`

## Problem / goal

Local fixture identities failed open. Whenever `DAVDEPLOY_HOSTED_MODE` was not `true`:

- `POST /api/v1/auth/local-login` issued a 30-minute token for any fixture user, including `administrator`.
- With no OIDC/JWKS settings, `configured_verifier()` fell back to `LocalIdentityVerifier`, which accepts HS256 tokens signed with `DAVDEPLOY_LOCAL_SIGNING_KEY`. That key defaults to a value published in this repository.

The hosted Lambda and durable App Runner configurations set hosted mode, so no deployed service is known to be exposed. The Kubernetes base manifest does not set hosted mode, and the App Runner runtime sets it to `false` when the durable database is disabled, so the default mattered.

Goal: local fixture login, token issuing and token verification work only with an explicit `DAVDEPLOY_LOCAL_FIXTURE_AUTH=true`, and never in hosted mode.

## Current repo state

- `main` at `d2bbc89`.
- `apps/api/src/davdeploy/security.py`: `issue_local_token`, `LocalIdentityVerifier`, `configured_verifier`, and an unused `verify_local_token_for_test` helper.
- `apps/api/src/davdeploy/main.py`: `local_login` checked only hosted mode.
- `docker-compose.yml` `api` and `worker` services and the demo/e2e scripts depend on local login.

## Research / references used

- Local code and Terraform only: `security.py`, `main.py`, `docker-compose.yml`, `infrastructure/terraform/app-runner-runtime/main.tf`, `infrastructure/terraform/serverless-control-plane/main.tf`, `infrastructure/kubernetes/base/deployment.yaml`, `scripts/validate_environment.py`.

## Work planned for the PR

- Add `local_fixture_auth_enabled()`: true only when `DAVDEPLOY_LOCAL_FIXTURE_AUTH` is exactly `true` (case-insensitive) and hosted mode is off.
- Require it in the local-login endpoint and in `issue_local_token` (404 otherwise), and before falling back to `LocalIdentityVerifier` (503 otherwise).
- Remove the unused `verify_local_token_for_test`, which accepted the same tokens without any mode check.
- Opt in the Compose `api` and `worker` services and the test suite (`tests/conftest.py`).
- Make `scripts/validate_environment.py` reject the opt-in in hosted mode.
- Document the setting in `docs/identity-browser-boundary.md` and `docs/architecture/agent-interfaces.md`.

## Acceptance criteria

- [x] With the setting unset or not `true`, local login returns 404, the issuer refuses, and authenticated requests fail with 503 when no OIDC is configured.
- [x] A token minted while enabled is rejected once the setting is removed.
- [x] Hosted mode overrides the opt-in.
- [x] With the opt-in, local login and verification work as before; Compose and the test suite opt in.
- [ ] PR-head CI passes, including `local-e2e`, which uses local login through Compose.

## Acceptance status

- Met: all code, test and documentation criteria, verified locally.
- Pending: PR-head CI.

## Tests / validation performed

- `.venv/bin/python -m pytest -q tests/test_local_fixture_auth.py tests/test_security_identity.py` — 13 passed.
- `.venv/bin/python -m pytest -q` — full suite passed (count in the PR verification report).
- `.venv/bin/python -m ruff check apps/api/src tests scripts` — passed.
- `.venv/bin/pyright` — 0 errors.
- `python scripts/export_openapi.py --write` — regenerated `contracts/openapi-v1.json` after CI run `48109550440` failed `make openapi-check` on the changed endpoint description.

## Evidence files produced

- `docs/tickets/ticket681.md`

## Boundaries

Authentication defaults only. No AWS call, Terraform change or change to the OIDC/JWKS path. Deployed environments that set OIDC are unaffected. Anyone running the API outside Compose without OIDC must now set `DAVDEPLOY_LOCAL_FIXTURE_AUTH=true`.

## Follow-up work

- Set `DAVDEPLOY_HOSTED_MODE=true` in the Kubernetes base manifest before it is ever applied.
