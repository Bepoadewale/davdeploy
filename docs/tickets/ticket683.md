# ticket683 — move runner credential routes out of main.py and type their wire contracts

PR: https://github.com/Bepoadewale/davdeploy/pull/683
Branch: `refactor/runner-credential-routes`

## Problem / goal

`main.py` held about 1,150 lines of credential issuance for the fixed CodeBuild runners: four routes of 180 to 260 lines each, plus their authorization helpers. The response documents were untyped dicts built separately from the runner clients that parse them, and nothing tested a server response against a client.

That gap hid a live contract break. PR #422 (2026-11-17) added `plan_role_profile_version` and `plan_role_profile_sha256` to the `/api/v1/nova-plan/credentials` response, but the runner client `nova_plan_credentials._validate_credentials_document` requires an exact seven-field set. Every plan credential response since then fails the runner with "Nova plan credential response shape is invalid". The server test checked the new fields and the client test used a stale seven-field fixture, so both passed.

Goal: move credential issuance into its own module, define its wire contracts once for both sides, fix the plan contract break, and test server responses through the real client validators.

## Current repo state

- `main` at `d2bbc89`; `main.py` 3,231 lines.
- Routes: `POST /api/v1/terraform-state/credentials`, `/api/v1/nova-plan/credentials`, `/api/v1/nova-apply/credentials`, `/api/v1/nova-apply/input`, all `include_in_schema=False`.
- Runner clients: `nova_plan_credentials.py`, `nova_apply_clients.py`, `nova_terraform_state_client.py`. They use only the standard library and botocore.
- `pyrightconfig.json` covered only `state.py`.

## Research / references used

- Local code and tests only. Reproduced the break by passing the server's response shape to the client validator: "Nova plan credential response shape is invalid".
- `git log -S` on the response fields to date the server change to PR #422.

## Work planned for the PR

- Commit 1, pure move: the four routes and their helpers move to `apps/api/src/davdeploy/runner_credentials.py` behind an `APIRouter`, included at the same position. `POST /terraform-state/credentials` therefore stays ahead of `/terraform-state/{state_id}`. Tests patch the new module. `main.py` drops to 2,050 lines.
- Commit 2, typed contracts: add `credential_contracts.py` (standard library only), with `TypedDict` documents for the plan, apply and Terraform state credentials, their exact field sets, and one STS-to-wire converter.
  - Routes build responses from these types. The plan and apply routes convert STS credentials before writing the audit event, so incomplete STS output is refused (403) and never recorded as issued. The plan route previously did not check that the three credential strings were present.
  - The three clients check documents against the shared field sets. The plan client now accepts and validates the two role-profile fields; the state client now requires the exact field set.
  - Server tests feed real route responses to the real client validators. The plan test fails against the old client with the production error.
  - `pyrightconfig.json` now also covers `credential_contracts.py` and `runner_credentials.py`. Four places where pyright could not prove a value was present get explicit checks; each was already rejected by an earlier condition at runtime.

## Acceptance criteria

- [x] Credential routes and helpers live outside `main.py`, with route order and OpenAPI output unchanged.
- [x] Server and clients share one definition of each credential document.
- [x] The plan credential response passes the plan runner's validator; a test proves the old client failed.
- [x] Apply and Terraform state responses pass their clients' validators in tests.
- [x] Incomplete STS credentials are refused before an issuance audit event is written.
- [x] `pyright` covers the two credential modules with 0 errors.
- [ ] PR-head CI passes.

## Acceptance status

- Met: all code criteria, verified locally.
- Pending: PR-head CI. Hosted Nova plan acceptance is not run by this PR.

## Tests / validation performed

- `.venv/bin/python -m pytest -q` — 2375 passed.
- Old plan client plus the new round-trip test — fails with `NovaPlanCredentialError: Nova plan credential response shape is invalid`.
- `.venv/bin/pyright` — 0 errors (now 3 files).
- `.venv/bin/python -m ruff check apps/api/src tests scripts` — passed.
- `python scripts/export_openapi.py` — snapshot unchanged.

## Evidence files produced

- `docs/tickets/ticket683.md`

## Boundaries

No AWS call or hosted run. The plan credential fix changes the runner client, so it takes effect when the runner package is next built from `main`. The apply and state wire formats are unchanged. The state client now rejects extra fields, which the server never sends.

## Follow-up work

- Run one protected hosted Nova plan to confirm credential bootstrap now succeeds end to end.
- The three runner client modules have 13 existing pyright errors; add them to the pyright gate after fixing those.
