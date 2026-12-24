# ticket747: let the exact-plan apply build reach its IAM-authorized runner routes past the edge guard

PR: https://github.com/Bepoadewale/davdeploy/pull/747
Branch: `fix/edge-guard-apply-runner-routes`

## Problem / goal

With #746 deployed, apply build `aef8b72c` for run 46acbdf9 names its refusal: `HTTP 403: This API is available through the DavDeploy edge endpoint.`

The edge-origin guard in `main.py` lets runner roles bypass the edge only on `/api/v1/terraform-state/credentials` and `/api/v1/nova-plan/credentials`. The apply build also calls `/api/v1/nova-apply/input` and `/api/v1/nova-apply/credentials`, so it could never fetch its input.

## Current repo state

- `main` at `0a7ae2c` (after #746).

## Research / references used

- The build log line from #746.
- `main.py` edge guard.
- `serverless-control-plane/main.tf` routes: `POST /api/v1/nova-apply/input` and `/credentials` are IAM-authorized, with `overwrite:header.x-davdeploy-bootstrap-principal = $context.identity.userArn`.

## Work planned for the PR

- When the apply runner is ready and the gateway-injected principal is the exact apply role, `POST` to those two paths passes the edge guard. Each endpoint still runs its own build, run and approval checks.
- Add a test: the apply role is admitted on both routes; another role, no principal, a GET, an unrelated route, and a disabled runner are all blocked. It fails without the fix.

## Acceptance criteria

- [x] The test fails before the fix and passes after; the full suite passes.
- [ ] PR-head CI passes.
- [ ] The next hosted retry gets past the input fetch.

## Acceptance status

- Met locally.

## Tests / validation performed

- `pytest -q`, `make lint`, `pyright` and `make openapi-check` pass.

## Evidence files produced

- `docs/tickets/ticket747.md`

## Boundaries

- This follows the same trust basis as the existing plan-runner bypass: IAM-authorized routes whose principal header API Gateway overwrites.

## Follow-up work

- None.
