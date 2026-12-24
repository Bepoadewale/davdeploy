# ticket732 — state Nova's sizing bounds in the blueprint selection task

PR: https://github.com/Bepoadewale/davdeploy/pull/732
Branch: `fix/nova-selection-bounds`

## Problem / goal

A hosted fitness-backend request whose plan revision carried customer usage ranges failed twice with `NOVA_GENERATION_FAILED` / `proposal_invalid`. Those ranges include `average_billed_duration_ms` up to 300.

A local call with the same document returned `"timeout_seconds": 300`, twice. The schema maximum is 120. Nova 2 Lite ignores the JSON-schema maximum and appears to reuse the 300 ms duration as a timeout in seconds.

## Current repo state

- `main` at `253fb36`.

## Research / references used

- `nova_blueprint_selection.select_blueprint` and `SelectionResponse`.
- Local Nova calls (executed).

## Work planned for the PR

- The task text states the allowed `memory_mb` values and that `timeout_seconds` is a whole number of seconds from 1 to 120. It also says the plan's usage durations are milliseconds, not timeouts.
- Prompt version `nova-blueprint-selection-v4`.
- Validation stays strict: no clamping.

## Acceptance criteria

- [x] Real selection on the usage-range revision: 4/4 valid (256 MB, 30 s) (executed).
- [x] Original revision without usage ranges: 2/2 valid (executed).
- [x] A test asserts that the task states the bounds.
- [ ] PR-head CI passes; the hosted run reaches a validated proposal.

## Acceptance status

- Met locally.

## Tests / validation performed

- `pytest -q`, `make lint`, `pyright`: passed.

## Evidence files produced

- `docs/tickets/ticket732.md`

## Boundaries

- Model output is still validated strictly against `SelectionResponse`.

## Follow-up work

- Report which selection check failed (schema, unsupported or mismatch) as a safe category in the generation diagnostics.
