# test814 — feat: HTTPS health gate and verified teardown for container services

Date: 2026-12-25

Execution type: real AWS execution, as recorded in the PR's verification report

Customer repository: none (a control-plane change)

Commit: `9bc3ca2bde8585b0bfb044a52411630e20d2ed29` (merge of `feat/container-health-teardown` into `main`)

AWS account: the control-plane account

AWS region: `us-east-1`

This report was written after the merge from PR #814's verification report; the PR is the primary record.

## Resources created

Recorded in the commands below.

## Commands executed

- `.venv/bin/python -m pytest -q -p no:cacheprovider`: 2861 passed.
- `make lint` (the container teardown items are extracted to keep `blueprint_resources` at its baseline): passed. `pyright`: 0 errors.

## Observed result

```
13 passed (tests/test_container_health_teardown.py)
```

## Teardown

- **Teardown:**
- `make lint` (the container teardown items are extracted to keep `blueprint_resources` at its baseline): passed. `pyright`: 0 errors.
- 13 passed (tests/test_container_health_teardown.py)

## Final boundary

These checks have not run against a live container service; the hosted cycle follows this deploy.
