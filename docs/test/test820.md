# test820 — fix: plan static websites however they are worded, without a runtime monitoring charge

Date: 2026-12-26

Execution type: real AWS execution, as recorded in the PR's verification report

Customer repository: none (a control-plane change)

Commit: `2f98e77f6af9896814bca6ca9be17ad2d2ff0b37` (merge of `fix/planner-static-websites` into `main`)

AWS account: the control-plane account

AWS region: `us-east-1`

This report was written after the merge from PR #820's verification report; the PR is the primary record.

## Resources created

Recorded in the commands below.

## Commands executed

- `.venv/bin/python -m pytest -q -p no:cacheprovider`: 2895 passed.
  - New: a static website under four wordings at 50 USD selects `aws-s3-cloudfront-static`.
  - New: `statistics_api` and `web_api` are not static.
- `make lint`, `pyright`: pass.

## Observed result

```
'state': 'NEEDS_INPUT', 'spec': {'workload_type': 'static_website', ... 'monthly_budget_usd': 50
```

## Teardown

No teardown recorded in the PR.

## Final boundary

Hosted intent-to-plan for the calculator site runs after deploy.
