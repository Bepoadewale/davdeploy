# ticket801: teardown can finish after its Aurora cluster is already gone

PR: https://github.com/Bepoadewale/davdeploy/pull/801
Branch: `fix/teardown-prepare-after-cluster-gone`

## Problem / goal

A teardown cut off by the old apply bound was killed mid-apply, after AWS had deleted the Aurora cluster and taken its final snapshot. Terraform's state still lists the cluster. The finishing teardown (5 network deletes) then failed with `blueprint teardown could not be prepared`: preparation found the state's final snapshot already present and refused, as if a second snapshot would collide.

## Current repo state

`main` at `422cc29` (PR #800).

## Research / references used

- Retried apply run `45332ce5`: `blueprint teardown could not be prepared`.
- RDS: no cluster. Snapshot `…-final-9ca4b6dfb079` available.

## Work planned for the PR

- Preparation looks up which state clusters still exist.
- It refuses a pre-existing final snapshot only while a live cluster could still take one.
- It turns off deletion protection only on live clusters.

Verification is unchanged: it still requires every resource gone and the snapshot retained.

## Acceptance criteria

- [x] The hosted case prepares without changes.
- [x] A leftover snapshot with a live cluster is still refused.
- [x] The new test fails without the fix.
- [x] Suite, lint and pyright pass.

## Acceptance status

Met locally. The hosted finishing teardown follows the deploy.

## Tests / validation performed

`pytest`: 2,770 passed.

## Evidence files produced

None.

## Boundaries

Teardown preparation only.

## Follow-up work

The PostgreSQL certification cycle.
