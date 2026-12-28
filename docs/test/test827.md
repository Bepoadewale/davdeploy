# test827 — Plan browser-only frontends as static websites

Date: 2026-12-26

Execution type: real AWS execution, as recorded in the PR's verification report

Customer repository: none (a control-plane change)

Commit: `3681cf77ae00dd803c34b91dcd02be50098b86b1` (merge of `fix/static-frontend-wording` into `main`)

AWS account: the control-plane account

AWS region: `us-east-1`

This report was written after the merge from PR #827's verification report; the PR is the primary record.

## Resources created

- The hosted npm-build deploy of davdeploy-frontend runs after this is deployed.

## Commands executed

- `.venv/bin/python -m pytest -q -p no:cacheprovider`: 2954 passed.
- `make lint PY=.venv/bin/python`: passed.
- `.venv/bin/pyright`: 0 errors.

## Observed result

The live request that motivated this returned `409 no viable architecture: ... workload needs a runtime, not static hosting` for spec `workload_type: web_frontend`, `containerized: false`, `stateful: false`, `event_driven: false`, budget 50 USD.

## Teardown

No teardown recorded in the PR.

## Final boundary

The hosted npm-build deploy of davdeploy-frontend runs after this is deployed.
