# ticket746: report the API status and refusal reason when the apply runner cannot fetch its input

PR: https://github.com/Bepoadewale/davdeploy/pull/746
Branch: `fix/apply-input-error-detail`

## Problem / goal

Retried apply build `bae37743` for run 46acbdf9 failed with "exact approved apply input could not be retrieved". The input endpoint has seven distinct 403/409/503 refusals, and the client collapsed them all into "request was rejected". The API logs no request details, and it handled the request in 285 ms with no traceback.

## Current repo state

- `main` at `bc90e10` (after #745).

## Research / references used

- The build log line added in #744.
- `get_nova_apply_input` refusal conditions.
- `nova_apply_clients._signed_post`.

## Work planned for the PR

- `_signed_post` includes the HTTP status and the API's `detail` string, clipped to 160 printable characters.
- The runner passes a NovaApplyApiError's text into its failure line. The input fetch moves into `_fetch_apply_input`, to keep the complexity ratchet.
- Add a test for a 409 with a detail.

## Acceptance criteria

- [x] Test: the error reads `Nova apply API request was rejected (HTTP 409: …)`.
- [ ] PR-head CI passes.
- [ ] The next hosted retry names the refusal.

## Acceptance status

- Met locally.

## Tests / validation performed

- `pytest -q`, `make lint` and `pyright` pass.

## Evidence files produced

- `docs/tickets/ticket746.md`

## Boundaries

- Only DavDeploy's own fixed refusal strings and status codes are logged, in DavDeploy's own build log.

## Follow-up work

- Fix the refusal this reveals.
