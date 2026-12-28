# test828 — Name each deployment's final database snapshot by its plan run

Date: 2026-12-26

Execution type: real AWS execution, as recorded in the PR's verification report

Customer repository: none (a control-plane change)

Commit: `fb79f7ba5d25c3de8f75f9dafd09624d3efd4f02` (merge of `fix/unique-final-snapshot` into `main`)

AWS account: the control-plane account

AWS region: `us-east-1`

This report was written after the merge from PR #828's verification report; the PR is the primary record.

## Resources created

- The hosted recovery (update plan, then teardown) runs after this is deployed.

## Commands executed

- `.venv/bin/python -m pytest -q -p no:cacheprovider`: 2954 passed.
- `make lint PY=.venv/bin/python`: passed.
- `.venv/bin/pyright`: 0 errors.

## Observed result

- The live teardown build ended with `DavDeploy exact-plan apply did not complete (blueprint teardown could not be prepared)`.
- The customer account already held `davdeploy-c17534630b5dfcafebe9-final-58e6a5e4771d`, kept by an earlier teardown of the same revision.

## Teardown

- Name the PostgreSQL blueprint's Aurora final snapshot per plan run instead of per revision. A redeploy of an approved revision after a teardown otherwise reuses the snapshot name the first teardown kept, and the second teardown can never run.
- The live teardown build ended with `DavDeploy exact-plan apply did not complete (blueprint teardown could not be prepared)`.
- The customer account already held `davdeploy-c17534630b5dfcafebe9-final-58e6a5e4771d`, kept by an earlier teardown of the same revision.
- The hosted recovery (update plan, then teardown) runs after this is deployed.

## Final boundary

The hosted recovery (update plan, then teardown) runs after this is deployed.
