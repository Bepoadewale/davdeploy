# ticket694 — type-check the Nova runner client modules

PR: https://github.com/Bepoadewale/davdeploy/pull/694
Branch: `quality/pyright-runner-clients`

## Problem / goal

`nova_plan_credentials.py`, `nova_apply_clients.py` and `nova_terraform_state_client.py` run on the runner and parse the credential responses that PR #683 typed on the server side. They had 13 pyright errors and were outside the type-check gate.

## Current repo state

- `main` at `5b611d7`. Pyright covered five modules.

## Research / references used

- Local code only.

## Work planned for the PR

- Type the injectable opener as `Callable[..., Any]` in all three clients (the state client already did).
- Add `_signed_body()`, which requires the SigV4-signed body to be bytes before it is sent. The clients always build bytes, so behaviour is unchanged; a non-bytes body now fails with the module's own error.
- Check `expires_at` is a string before parsing it. A non-string already failed with the same error, through `TypeError`.
- In the state client, build the backend from the trusted addresses it has just checked the response against, instead of the response values. They are equal by that check.
- Add the three modules to `pyrightconfig.json`.

## Acceptance criteria

- [x] Pyright reports 0 errors across all eight configured modules.
- [x] Full suite passes with no test changes.
- [ ] PR-head CI passes.

## Acceptance status

- Met: verified locally.
- Pending: PR-head CI.

## Tests / validation performed

- `.venv/bin/pyright` — 0 errors.
- `make lint` — passed, including the complexity ratchet.
- `.venv/bin/python -m pytest -q` — 2411 passed.

## Evidence files produced

- `docs/tickets/ticket694.md`

## Boundaries

No change to accepted or rejected responses.

## Follow-up work

None.
