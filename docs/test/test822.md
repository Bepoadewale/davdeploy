# test822 — feat: plan and apply static site revisions with their verified archive

Date: 2026-12-26

Execution type: real AWS execution, as recorded in the PR's verification report

Customer repository: none (a control-plane change)

Commit: `db922ab67dff499b3fe7cd2d975496cec14094f4` (merge of `feat/static-site-plan-path` into `main`)

AWS account: the control-plane account

AWS region: `us-east-1`

This report was written after the merge from PR #822's verification report; the PR is the primary record.

## Resources created

Recorded in the commands below.

## Commands executed

- `.venv/bin/python -m pytest -q -p no:cacheprovider`: 2929 passed (new `tests/test_static_site_plan_path.py`, 15 tests).
- `make lint`, `pyright` (0 errors), `make openapi-check`, `scripts/terraform-validate.sh`: pass.

## Observed result

```
2929 passed, 1 warning
All checks passed!
Success! The configuration is valid.
```

## Teardown

- teardown restores nothing.

## Final boundary

A hosted plan of a static revision also needs plan access for the CloudFront types and the apply scope, which come in the next PR.
