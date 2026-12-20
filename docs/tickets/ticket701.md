# ticket701 — type-check the plan pricing module

PR: https://github.com/Bepoadewale/davdeploy/pull/701
Branch: `quality/pyright-plan-pricing`

## Problem / goal

The PR #696 and #697 splits let pyright analyse code it previously gave up on. `generated_plan_pricing.py` had 23 errors and `generated_plan_policy.py` 74; neither module was in the pyright gate. Fix the pricing module completely and add it to the gate, fix the policy helper annotation the #697 hoist exposed, and record the rest of the policy module as the next slice.

## Current repo state

- `main` at `a44a5f6`.

## Research / references used

- `pyright` output for both modules; caller guards for each optional value.

## Work planned for the PR

- Batch requirements: read `VCPU`/`MEMORY` by key inside the existing `try`, adding `KeyError` to its handler. A missing value already failed there through `TypeError`.
- Batch job: restate the dict check the `job_valid` flag already makes, so `properties` is known to be a dict; treat a missing awslogs group name like a configuration error, which the helper's contract already guarantees.
- Lambda log groups: `_checked_log_group_name` fails closed on a name the earlier `None` check already excludes; the second loop keeps `get(None)` finding no group.
- SQS: type the expected-usage map.
- Aurora: narrow the four usage ranges once, failing closed if a caller ever skipped its `None` check.
- Policy: widen `_vpc_references_only_targets`'s `expected` annotation to the sets callers actually build.
- Add `generated_plan_pricing.py` to `pyrightconfig.json`.

## Acceptance criteria

- [x] Pyright: 0 errors with the pricing module in the gate.
- [x] Every pricing call in the full suite returns identical results under `main`'s whole module and this one.
- [x] Complexity ratchet unchanged (an earlier draft grew two functions and was reworked).
- [ ] PR-head CI passes.

## Acceptance status

- Met: verified locally. Pending: PR-head CI.

## Tests / validation performed

- Differential check (scratch pytest plugin, not committed): loaded `main`'s `generated_plan_pricing.py` as a separate module sharing class objects, and on every call during the full suite compared its result or error with this branch's. 204 calls, 204 identical.
- `.venv/bin/pyright` — 0 errors. `make lint` — passed with the baseline unchanged. `.venv/bin/python -m pytest -q` — 2491 passed.

## Evidence files produced

- `docs/tickets/ticket701.md`

## Boundaries

No pricing or approval change. One `type: ignore[arg-type]` remains where `get(None)` deliberately finds no group.

## Follow-up work

- `generated_plan_policy.py` still has 70 pyright errors, mostly `dict.get` on values that may be `None`. Fix them in slices with the same differential check, then add it to the gate.
