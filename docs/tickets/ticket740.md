# ticket740: rebuild a plan result's apply scope from trusted inputs

PR: https://github.com/Bepoadewale/davdeploy/pull/740
Branch: `fix/persist-trusted-blueprint-apply-access`

## Problem / goal

Hosted run ed66f1ed (build 57f765f9) produced a READY `nova-apply-plan-scope.v3` apply scope with an open planning boundary, as #735 intended. It then failed persistence with `Failed check: Nova result manifest differs from verified run evidence.`

The service rebuilds the expected manifest from verified evidence, but it built the plan with no apply access. A READY scope could therefore never match.

## Current repo state

- `main` at `a65b7f6`.
- The apply runner, the broker and the customer apply-role stack are live.

## Research / references used

- `ProductService._persist_verified_nova_plan_result` (manifest rebuild).
- The stored build input and result, replayed locally.

## Work planned for the PR

- **`blueprint_apply_access_policy`:** the prefix-mode policy built from trusted inputs only.
- **`_trusted_apply_access_fields`:** keeps a reported READY scope only when it equals that recomputed policy. Anything else rebuilds as UNAVAILABLE, and the comparison rejects it.

## Acceptance criteria

- [x] Replaying the real hosted result rebuilds READY with a matching SHA, and a tampered policy is rejected (executed).
- [x] Tests cover the matching, tampered, other-tenant and unavailable cases.
- [ ] PR-head CI passes.
- [ ] After deploy, reconciling run ed66f1ed reaches review with approval allowed.

## Acceptance status

- Met locally.

## Tests / validation performed

- `pytest -q`, `make lint` and `pyright` pass.

## Evidence files produced

- `docs/tickets/ticket740.md`

## Boundaries

- The exact-ARN (non-blueprint) scope still rebuilds as UNAVAILABLE, as before. The service has no resource changes to recompute it from.

## Follow-up work

- Gate 3 and gate 4 on run ed66f1ed.
