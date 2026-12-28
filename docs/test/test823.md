# test823 — feat: plan, apply, check and tear down the static website (apply scope v13, profiles v14 and v5)

Date: 2026-12-26

Execution type: real AWS execution, as recorded in the PR's verification report

Customer repository: none (a control-plane change)

Commit: `4ce0bf7b00ce527faca56a1fc9d127e8bb949268` (merge of `feat/static-site-apply-scope` into `main`)

AWS account: the control-plane account

AWS region: `us-east-1`

This report was written after the merge from PR #823's verification report; the PR is the primary record.

## Resources created

Recorded in the commands below.

## Commands executed

- Live `iam:SimulateCustomPolicy` (new inline and managed ceiling, with the session as boundary):
  - static: 34/34 allowed; foreign untagged distribution: `explicitDeny`; other tenant bucket: `explicitDeny`;
  - container: 80/80 allowed;
  - Lambda bucket S3 actions: 33/33 allowed.
- `pytest`: 2941 passed (new `tests/test_static_site_apply.py`). `make lint`, `pyright`, `make openapi-check`, `scripts/terraform-validate.sh`: pass.

## Observed result

```
checked 34 denied 0
foreign untagged ['explicitDeny', 'explicitDeny']
other tenant bucket ['explicitDeny']
container checked 80 denied 0
lambda bucket {'allowed'} 33
```

## Teardown

- **Bucket:** `force_destroy` is false; teardown empties the bucket.
- **Teardown:** verifies the distribution and access control are gone.
- The hosted apply, health check and teardown run after the templates are published and the stacks updated.

## Final boundary

The hosted apply, health check and teardown run after the templates are published and the stacks updated.
