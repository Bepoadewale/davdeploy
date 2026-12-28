# test891 — Project spend limits with AWS Budgets alerts

Date: 2026-12-27

Execution type: real AWS execution, as recorded in the PR's verification report

Customer repository: none (a control-plane change)

Commit: `c98249bb1cdc2f3a82aaaf9426b45fb5cd9306db` (merge of `feat/spend-limits` into `main`)

AWS account: the control-plane account

AWS region: `us-east-1`

This report was written after the merge from PR #891's verification report; the PR is the primary record.

## Resources created

Recorded in the commands below.

## Commands executed

- `.venv/bin/python -m pytest -q tests -p no:cacheprovider`: 3286 passed.
- `make lint`: All checks passed; complexity 92 (baseline 92).
- `make openapi-check`: snapshot matches.
- `aws cloudformation validate-template` for `customer-spend-role.yaml` and `customer-connect.yaml`: valid.

## Observed result

```
3286 passed, 1 warning
Complexity: 92 functions over 15 (baseline 92)
OpenAPI v1 snapshot matches the FastAPI application.
customer-spend-role valid
customer-connect valid
```

## Teardown

- The budget follows the deployment: it is created after an apply and deleted after a verified teardown. Failures are recorded and retried, and never fail an apply.

## Final boundary

- The live budget creation in a real account, and an AWS alert email arriving: checked after deploy.
- Activating the cost tag in a real account. AWS accepts it only after the tag appears in billing data.
