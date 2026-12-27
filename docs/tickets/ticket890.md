# ticket890: a teardown keeps or discards its database's final snapshot

PR: #890
Branch: feat/teardown-snapshot-choice

## Problem / goal

Tearing down a PostgreSQL blueprint always keeps an Aurora final snapshot in
the customer's account. That is the right default: deleting a database cannot
be undone. But customers were never told, so the snapshot stayed billed with
no notice: the cross-account certification left
`davdeploy-793299cdaef585050a65-final-75990aa8869f` in account 381491967415.
For test and demo data, customers also had no way to say "no backup".

Goal: report every kept snapshot on the finished teardown, and let an
administrator choose, when starting a teardown, to delete the database without
one. Keeping it stays the default.

## Current repo state

- `nova_blueprints.py` and `nova_container_blueprint.py` set
  `skip_final_snapshot = false` with a per-deployment `final_snapshot_identifier`.
- `nova_teardown.verify_blueprint_teardown` already records the snapshot as
  `retained`, but no API payload exposed it.
- The customer apply role has no `rds:DeleteDBClusterSnapshot`, and its policy
  is verified for an exact match, so adding that action would mark every
  existing connection outdated until its stack was updated.

## Research / references used

- Terraform's AWS provider reads `skip_final_snapshot` and
  `final_snapshot_identifier` from state when it destroys `aws_rds_cluster`,
  so a saved destroy plan cannot skip the snapshot.
- RDS `DeleteDBCluster` accepts a cluster whose instances are already
  deleting, and takes `SkipFinalSnapshot`.
- The apply session (`NOVA_APPLY_SESSION_SECONDS = 3600`) already allows
  `rds:DeleteDBInstance` and `rds:DeleteDBCluster` on the tenant's prefix, and
  the role ceiling grants both.
- `test_apply_window_bounds_agree_from_broker_to_runner` records that an
  Aurora writer and cluster take over 12 minutes to delete.

## Work planned for the PR

- `POST /generated-plan-artifacts/{id}/apply` takes
  `database_final_snapshot: RETAIN | DISCARD` (default `RETAIN`). Only a
  destroy-only teardown may send `DISCARD`. The choice is bound into the
  request document (present only when `DISCARD`, so earlier digests stay the
  same), its idempotency and its audit record.
- The runner input carries it, and the apply contract refuses `DISCARD` on any
  plan that is not destroy-only.
- `prepare_blueprint_teardown(discard_final_snapshot=True)` deletes the
  tenant's Aurora instances, then its cluster with `SkipFinalSnapshot`. It
  waits up to 25 minutes until both are gone, then the saved destroy plan
  runs. The apply bound then becomes what both credentials still cover,
  refused below 15 minutes.
- Verification reports the snapshot `discarded` once it is confirmed absent,
  and `retained` if one exists. The result validator accepts `discarded`.
- The artifact detail adds `database_final_snapshot_choice` (a teardown whose
  session acts on RDS). The apply-run payload adds `database_snapshots`
  (name, status, region).

## Acceptance criteria

- Without a choice, a teardown behaves exactly as before.
- `DISCARD` is refused for deployments at the API, in the runner contract,
  and for unknown values.
- With `DISCARD`, the database is deleted with no snapshot before the destroy
  plan, and the teardown reports it `discarded`.
- A finished teardown lists each kept or discarded snapshot.

## Acceptance status

Met in tests. The hosted Aurora path is verified after deploy (see the PR).

## Tests / validation performed

- `pytest` (3269 passed), `make lint`, `make openapi-check`.
- New: tests/test_teardown_snapshot_choice.py, and discard cases in
  tests/test_nova_teardown.py and tests/test_nova_apply_codebuild.py.

## Evidence files produced

None.

## Boundaries

- No change to the customer role or its templates, and no change to the plan
  policy. The default keeps the snapshot.

## Follow-up work

- The frontend offers the choice and shows the snapshots (davdeploy-frontend).
