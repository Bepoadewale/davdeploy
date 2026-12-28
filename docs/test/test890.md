# test890 — Let a teardown keep or discard its database's final snapshot

Date: 2026-12-27

Execution type: real AWS execution, as recorded in the PR's verification report

Customer repository: none (a control-plane change)

Commit: `a9bddbb23b36928f0df7ec5256195b14e261166d` (merge of `feat/teardown-snapshot-choice` into `main`)

AWS account: the control-plane account

AWS region: `us-east-1`

This report was written after the merge from PR #890's verification report; the PR is the primary record.

## Resources created

Recorded in the commands below.

## Commands executed

- `.venv/bin/python -m pytest -q tests`: 3269 passed.
- `make lint`: passed (complexity baseline 92 kept).
- `make openapi-check`: snapshot matches.

## Observed result

- Cross-account Postgres teardown record, before this change: `{"checked": 14, "retained": [{"code": "RETAINED", "kind": "final_snapshot", "name": "davdeploy-793299cdaef585050a65-final-75990aa8869f"}], "status": "DESTROYED_VERIFIED", "survivors": []}`. The snapshot was recorded but never shown to the customer.

## Teardown

- Tearing down a PostgreSQL deployment always kept an Aurora final snapshot in the customer's account. That's the right default, since deleting a database can't be undone, but customers were never told it existed or that it is billed. The cross-account test left one behind, and customers had no way to say "no backup" for test data.
- **Reporting:** a finished teardown now lists each database snapshot (`database_snapshots`: name, region, `RETAINED` or `DISCARDED`).
- **Choice:** `POST /generated-plan-artifacts/{id}/apply` takes `database_final_snapshot: RETAIN | DISCARD`, defaulting to `RETAIN`. Only a destroy-only teardown may discard; the API and the runner contract both enforce this.
- **How discarding works:** a saved destroy plan can't skip the snapshot, because Terraform reads `skip_final_snapshot` from state. So the runner deletes the instance, then the cluster with `SkipFinalSnapshot`, waits up to 25 minutes until both are gone, and then runs the saved plan. The apply then runs on what the credentials still cover, and is refused below 15 minutes.
- **No customer action needed:** the apply session already allows deleting the tenant's instances and clusters. Adding `rds:DeleteDBClusterSnapshot` instead would have marked every existing connection outdated.
- **Choice only where it applies:** the artifact detail adds `database_final_snapshot_choice`, so the UI offers it only for teardowns that delete a database.
- [x] Discard order, its time bound, its result record, and the default unchanged (tests/test_nova_teardown.py)
- [x] Contract refuses DISCARD outside a teardown; the apply bound after a discard (tests/test_nova_apply_codebuild.py)
- [x] Choice offered only for database teardowns; snapshots reported; unknown choice refused (tests/test_teardown_snapshot_choice.py)
- [ ] Hosted: deploy Container + Postgres, tear down with DISCARD, confirm no snapshot is left (run after deploy)
- Cross-account Postgres teardown record, before this change: `{"checked": 14, "retained": [{"code": "RETAINED", "kind": "final_snapshot", "name": "davdeploy-793299cdaef585050a65-final-75990aa8869f"}], "status": "DESTROYED_VERIFIED", "survivors": []}`. The snapshot was recorded but never shown to the customer.
- That Terraform's saved destroy plan treats the already-deleted Aurora instance and cluster as gone on AWS. This is checked by the hosted run after deploy.

## Final boundary

- That Terraform's saved destroy plan treats the already-deleted Aurora instance and cluster as gone on AWS. This is checked by the hosted run after deploy.
