# test830 — Show customers where a healthy deployment answers

Date: 2026-12-26

Execution type: real AWS execution, as recorded in the PR's verification report

Customer repository: none (a control-plane change)

Commit: `3ae12d006e95b96c353d8095c6ba6626e7565439` (merge of `feat/deployment-endpoint` into `main`)

AWS account: the control-plane account

AWS region: `us-east-1`

This report was written after the merge from PR #830's verification report; the PR is the primary record.

## Resources created

Recorded in the commands below.

## Commands executed

- `.venv/bin/python -m pytest -q -p no:cacheprovider`: 2974 passed.
- `make lint PY=.venv/bin/python`: passed.
- `.venv/bin/pyright`: 0 errors.
- `make openapi-check PY=.venv/bin/python`: snapshot matches.

## Observed result

Hosted static, container and PostgreSQL apply runs returned no address. Their keys were `id, project_id, plan_title, revision_id, revision_number, source_plan_run_id, artifact_id, plan_mode, state, created_at, started_at, finished_at, error_code, error_summary, execution_boundary`.

## Teardown

No teardown recorded in the PR.

## Final boundary

The hosted apply that records the first `endpoint` runs after this deploy.
