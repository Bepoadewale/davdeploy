# test897 — The role check can read the spend alerts policy

Date: 2026-12-27

Execution type: real AWS execution, as recorded in the PR's verification report

Customer repository: none (a control-plane change)

Commit: `44743a8e3cd1a37cfde01dad683fda0958c90638` (merge of `fix/spend-policy-self-read` into `main`)

AWS account: the control-plane account

AWS region: `us-east-1`

This report was written after the merge from PR #897's verification report; the PR is the primary record.

## Resources created

Recorded in the commands below.

## Commands executed

- `pytest tests`: 3292 passed, including new tests for the inspection read and the self-read statement.
- `make lint`: passed. `make openapi-check`: matched. `validate-template`: valid.
- Template host plan: 1 to add, 0 to change, 0 to destroy.

## Observed result

```
deploy artifact apply {'create_count': 9, ...} blockers ['PERMISSION_PREFLIGHT_FAILED']
deploy preflight 200 UNVERIFIABLE
```

## Teardown

- Template host plan: 1 to add, 0 to change, 0 to destroy.

## Final boundary

- The live deploy check and spend cycle, which run after publish.
