# test815 — feat: plan-role reads for the container web service (plan profile v4)

Date: 2026-12-25

Execution type: real AWS execution, as recorded in the PR's verification report

Customer repository: none (a control-plane change)

Commit: `b9b756b8d55b81166e599ccce070fbde7a171178` (merge of `feat/container-plan-profile` into `main`)

AWS account: the control-plane account

AWS region: `us-east-1`

This report was written after the merge from PR #815's verification report; the PR is the primary record.

## Resources created

Recorded in the commands below.

## Commands executed

- `.venv/bin/python -m pytest -q -p no:cacheprovider`: 2865 passed.
- `make lint`, `pyright` (0 errors), `make openapi-check`, `scripts/terraform-validate.sh`: pass.
- Hosted failure being fixed: plan build log `Nova plan runner failed closed; failure_code=PLAN_PERMISSION_PROFILE_DENIED`.

## Observed result

```
unsupported_resource_type None None proposal contains unsupported plan resource types
unsafe_resource_scope aws_cloudwatch_log_group name resource name cannot be safely scoped
CloudTrail (spike): 49 DescribeExpressGatewayService; 2 DescribeRepositories; 1 ListTagsForResource
```

## Teardown

No teardown recorded in the PR.

## Final boundary

The hosted plan and refresh are not run yet. They follow the template publish and the owner's discovery stack update.
