# test812 — fix: name the container image builder inside the deploy role's nova scope

Date: 2026-12-25

Execution type: real AWS execution, as recorded in the PR's verification report

Customer repository: none (a control-plane change)

Commit: `bf95996cb46e519590357c47bcd262c77b64e8d3` (merge of `fix/container-builder-name` into `main`)

AWS account: the control-plane account

AWS region: `us-east-1`

This report was written after the merge from PR #812's verification report; the PR is the primary record.

## Resources created

Recorded in the commands below.

## Commands executed

- `scripts/terraform-validate.sh`: valid.
- `pytest tests/test_nova_container_image_build.py`: 14 passed.

## Observed result

```
AccessDeniedException: ... davdeploy-terraform-apply-github ... is not authorized to perform: logs:CreateLogGroup on resource: ...:log-group:/aws/codebuild/davdeploy-container-image-build
```

## Teardown

No teardown recorded in the PR.

## Final boundary

The deploy follows the merge.
