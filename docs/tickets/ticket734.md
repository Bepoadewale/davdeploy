# ticket734 — accept the pricing object in a Nova plan result's safe summary

PR: https://github.com/Bepoadewale/davdeploy/pull/734
Branch: `fix/nova-result-summary-pricing-check`

## Problem / goal

With #733, the hosted reconciliation of run 5bcdc0cf reported `Failed check: Nova result safe summary is invalid`.

The check validated every summary key except `contains_sensitive_changes` as a non-negative integer, including `pricing`, which is an object. So every priced plan result was rejected, and no hosted plan could reach review.

Tests stubbed `_persist_verified_nova_plan_result`, so the bug went unnoticed.

## Current repo state

- `main` at `c73859e`.

## Research / references used

- `ProductService._persist_verified_nova_plan_result`.
- The stored result of build ad86d0c6, read locally.

## Work planned for the PR

- `_valid_result_summary` requires:
  - exactly the seven counts as non-negative integers (booleans are rejected);
  - a boolean `contains_sensitive_changes`;
  - a `pricing` object.
- A direct test covers the helper.

## Acceptance criteria

- [x] The stored hosted result passes the summary check and the pricing-evidence binding checks locally (executed).
- [x] The test covers the valid case and its malformed variants.
- [ ] PR-head CI passes; the hosted run reaches `PLAN_READY_REVIEW_ONLY`.

## Acceptance status

- Met locally.

## Tests / validation performed

- `pytest -q`, `make lint`, `pyright`: passed.

## Evidence files produced

- `docs/tickets/ticket734.md`

## Boundaries

- The check is unchanged apart from the pricing key.

## Follow-up work

- An end-to-end test of `_persist_verified_nova_plan_result` with a real-shaped result.
