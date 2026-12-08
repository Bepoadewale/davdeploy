# ticket697 — split _check_vpc_topology into focused VPC checks

PR: https://github.com/Bepoadewale/davdeploy/pull/697
Branch: `refactor/vpc-topology-sections`

## Problem / goal

`_check_vpc_topology` in `generated_plan_policy.py` had McCabe complexity 102, the second highest after the pricing function split in PR #696. It holds four nested reference helpers and a 213-line VPC endpoint check.

## Current repo state

- `main` at `a8705f4`.

## Research / references used

- AST data-flow check of the function's statements: which locals each section reads and writes, and where it returns early.

## Work planned for the PR

- Hoist the nested helpers to module level as `_vpc_attribute_references`, `_vpc_reference_matches`, `_vpc_bound_targets` and `_vpc_references_only_targets`. The three that read the plan take `document` explicitly. Their bodies are unchanged.
- Move sections, unchanged, into `_vpc_resource_shape_is_invalid`, `_check_vpc_subnets`, `_classify_vpc_route_tables`, `_check_vpc_gateway_bindings`, `_check_vpc_subnet_associations` and `_check_vpc_endpoints`.
- The early returns stay in `_check_vpc_topology`: unsupported types, invalid shape, unknown VPC values and the route-table count. Two pure lookups (`subnets`, `associations`) now run just before the shape check instead of between its steps.
- Lock the new values into `scripts/complexity_baseline.json`.

## Acceptance criteria

- [x] Every `_check_vpc_topology` call in the test suite gives identical findings and an identical return value or error under the old and new code.
- [x] Complexity of `_check_vpc_topology` falls from 102 to 7.
- [x] Lint, pyright and the full suite pass.
- [ ] PR-head CI passes.

## Acceptance status

- Met: verified locally.
- Pending: PR-head CI.

## Tests / validation performed

- Differential check (scratch pytest plugin, not committed): it wrapped `_check_vpc_topology` for the full suite. On each call it ran `main`'s implementation and the new one on deep copies of the same arguments, then compared the return value or error and the resulting findings. 632 calls, 632 identical.
- `.venv/bin/python -m pytest -q` — 2411 passed.
- `make lint` — passed. The baseline drops `_check_vpc_topology` (102) and adds `_check_vpc_endpoints` (38) and `_check_vpc_subnet_associations` (16).
- `.venv/bin/pyright` — 0 errors across configured modules.

## Evidence files produced

- `docs/tickets/ticket697.md`

## Boundaries

No policy decision changes. Section bodies are moved without edits, apart from the helper calls gaining `document`.

## Follow-up work

- With the helpers at module level, pyright can analyse them. Their existing `expected: set[str]` annotation is narrower than the sets callers build, which may contain `None` (4 reports). Fix this before adding the module to the pyright gate.
- `_check_vpc_endpoints` (38) is the next split candidate.
