# ticket756: accept Terraform's non-RFC4122 state lineage so tenant state can be saved

PR: https://github.com/Bepoadewale/davdeploy/pull/756
Branch: `fix/terraform-lineage-format`

## Problem / goal

After #753, hosted apply run e23c6ec0 still could not save state. The runner's new diagnostics printed `Failed to save state`, and the access log shows `POST /api/v1/terraform-state/c88bc9a2… 409`. No `terraform_state_writes` row exists, and the state row has no lineage or serial, so a check before the write refused it.

A local recording HTTP backend with Terraform 1.14.7 shows the first apply write: `serial=1 lineage=0741e8a9-73ba-c584-26e0-60e27430a085`. Terraform's lineage is random hex in UUID layout, with no RFC 4122 version or variant bits. `parse_terraform_state` required those bits, so every real Terraform state was refused as "malformed". The write path had never run in production, because plans don't write state.

## Current repo state

- `main` at `1ee0ff9` (after #755).

## Research / references used

- The recording backend: lock, then `POST ?ID=<lock> serial=1`, then unlock.
- Data API reads of `terraform_remote_states` and `terraform_state_writes`.

## Work planned for the PR

- Validate lineage as lowercase 8-4-4-4-12 hex, which Terraform writes. Other lineage values are still refused.
- Log the fixed refusal reason on a refused state write, so the next state-path failure is diagnosable from the API log.

## Acceptance criteria

- [x] A test with the recorded lineage fails without the fix; uppercase, short and non-hex lineages are still refused.
- [ ] PR-head CI passes.
- [ ] The next hosted apply saves state.

## Acceptance status

- Met locally.

## Tests / validation performed

- `pytest -q` (2,647 passed), `make lint` and `pyright`.

## Evidence files produced

- `docs/tickets/ticket756.md`

## Boundaries

- Lineage is still pinned after the first write. Lock, serial and credential checks are unchanged.

## Follow-up work

- Remove the orphans from run e23c6ec0, then run the hosted apply again.
