# ticket724 — keep the Nova blueprint rationale within its schema

PR: https://github.com/Bepoadewale/davdeploy/pull/724
Branch: `fix/nova-blueprint-rationale-length`

## Problem / goal

After #723, the hosted retry of run `68809ec9` failed with `NOVA_GENERATION_FAILED` / `proposal_invalid` and no feedback (prompt `nova-blueprint-selection-v2`).

A local reproduction against Bedrock used the same approved revision and the repo gateway (3 calls):
- Nova chose the correct `serverless-api-data-async-v1` each time.
- Each rationale ran past the schema's 500-character limit, so the whole answer was rejected.

## Current repo state

- `main` at `07ca1c3`.

## Research / references used

- `SelectionResponse.rationale` (`max_length=500`). The rationale becomes the proposal's first assumption and has no authority.

## Work planned for the PR

- Ask for one or two sentences under 300 characters.
- Shorten an over-long rationale before validation. Every other field stays strict.
- The prompt version is now `nova-blueprint-selection-v3`.

## Acceptance criteria

- [x] A long rationale is shortened, and an invalid memory value is still rejected (new test).
- [x] Local Bedrock reproduction: 3 of 3 selections compile (19 resources; rationales 138–170 characters).
- [ ] PR-head CI passes.

## Acceptance status

- Met: verified locally. Pending: CI and the hosted rerun.

## Tests / validation performed

- `pytest -q` — full suite passed. `make lint` and `pyright` — passed.
- Local Bedrock reproduction, before and after (6 Nova 2 Lite calls, about $0.013).

## Evidence files produced

- `docs/tickets/ticket724.md`

## Boundaries

The blueprint, memory and timeout stay strictly validated.

## Follow-up work

- Hosted retry.
