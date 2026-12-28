# test816 — fix: let the container apply role create a route table in its tagged VPC

Date: 2026-12-25

Execution type: real AWS execution, as recorded in the PR's verification report

Customer repository: none (a control-plane change)

Commit: `4b2abe2f093febf3b07ec2f281a857dce4dd1905` (merge of `fix/container-route-table-create` into `main`)

AWS account: the control-plane account

AWS region: `us-east-1`

This report was written after the merge from PR #816's verification report; the PR is the primary record.

## Resources created

Recorded in the commands below.

## Commands executed

- `.venv/bin/python -m pytest -q -p no:cacheprovider`: 2866 passed.
- `make lint`, `pyright` (0 errors), `scripts/terraform-validate.sh`: pass.
- IAM `simulate-custom-policy`, `ec2:CreateRouteTable`:
  - new policy: route-table with request tag allowed; without it explicitDeny; tagged VPC allowed; untagged VPC explicitDeny.
  - live v12 policy: route-table with request tag explicitDeny.
- IAM `simulate-principal-policy` with the new probes on the live (v12) role: the only denial is `ec2:CreateRouteTable` on `route-table`. The self-check now catches it.

## Observed result

```
DavDeploy terraform failure: EC2 CreateRouteTable 403 UnauthorizedOperation
denied on live role: [('ec2:CreateRouteTable', 'route-table/route-table-probe')]
```

## Teardown

No teardown recorded in the PR.

## Final boundary

The hosted apply follows the template publish and the stack update.
