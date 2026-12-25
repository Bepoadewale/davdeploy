# ticket796: the control plane accepts the relational teardown record the runner writes

PR: https://github.com/Bepoadewale/davdeploy/pull/796
Branch: `fix/teardown-result-accepts-relational-record`

## Problem / goal

The hosted PostgreSQL teardown destroyed all 20 resources, and the runner verified `DESTROYED_VERIFIED` with one retained final snapshot. The control plane still marked the run `RECONCILIATION_REQUIRED` / `APPLY_RESULT_NOT_VERIFIED`, because its result validator predates #788:

- It rejects the `retained` field.
- It knows only the five original resource kinds.
- It requires `davdeploy-` names, but network survivors are recorded by AWS ID.

## Current repo state

`main` at `04c8159` (PR #795).

## Research / references used

- Apply build `50eea8a4`, whose result says `DESTROYED_VERIFIED`, `checked` 10, `retained` one final snapshot.
- `nova_teardown.verify_blueprint_teardown`.

## Work planned for the PR

`_valid_teardown_outcome` accepts the runner's full record:

- An optional, non-empty `retained` list, holding only `RETAINED` final snapshots.
- The database and network kinds.
- `sg-`, `subnet-` and `vpc-` IDs, for the network kinds only.
- `NOT_RETAINED`, for final snapshots only.

A missing snapshot is still a survivor, so it can never read as destroyed.

## Acceptance criteria

- [x] The exact hosted record validates.
- [x] Malformed variants are refused.
- [x] The new test fails without the fix.
- [x] Suite, lint and pyright pass.

## Acceptance status

Met locally. After the deploy, the hosted run is re-reconciled from CodeBuild.

## Tests / validation performed

`pytest`: 2,766 passed.

## Evidence files produced

None.

## Boundaries

Result validation only. The runner is unchanged.

## Follow-up work

The full PostgreSQL certification cycle.
