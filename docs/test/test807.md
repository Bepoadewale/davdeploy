# test807 — feat: container web service blueprint plan, pricing and apply scope (v12)

Date: 2026-12-25

Execution type: real AWS execution, as recorded in the PR's verification report

Customer repository: none (a control-plane change)

Commit: `b35aa7302b142a9d273d5bc094620480018d96d6` (merge of `feat/container-web-service-blueprint` into `main`)

AWS account: `654654474502`

AWS region: `us-east-1`

This report was written after the merge from PR #807's verification report; the PR is the primary record.

## Resources created

Recorded in the commands below.

## Commands executed

- `.venv/bin/python -m pytest -q -p no:cacheprovider`: 2807 passed.
- `make lint PY=.venv/bin/python`: ruff clean; complexity ratchet passed (92 over 15, baseline 93).
- `.venv/bin/pyright`: 0 errors.
- `make openapi-check`: snapshot matches (regenerated for the new ECS Express address literals).
- `scripts/terraform-validate.sh`: valid.
- **Local replay of `GeneratedTerraformPlanRunner.plan`** against account 654654474502 (read-only plan, local state backend):
  - `PLAN OK 6.75.0`: 13 creates.
  - Findings: `container_managed_resources_review`, `container_public_endpoint_review`, `ecr_force_delete_pilot_review` (review only).
  - `PRICING COMPLETE 3626 6559` (minor units a month, minimum to maximum).
  - `APPLY nova-apply-plan-scope.v12`.
- **IAM `simulate-custom-policy`** (inline ceiling + container policy, with the container session as boundary): 80 of 80 probes allowed. Another tenant's service, an untagged VPC, PassRole to another role, and another repository were all denied.

## Observed result

```
APPLY nova-apply-plan-scope.v12
PRICING COMPLETE 3626 6559 []
checked 80 denied 0
NEG ecs:DeleteExpressGatewayService implicitDeny
NEG ec2:DeleteVpc explicitDeny
NEG iam:PassRole explicitDeny
NEG ecr:DeleteRepository implicitDeny
```

## Teardown

- Findings: `container_managed_resources_review`, `container_public_endpoint_review`, `ecr_force_delete_pilot_review` (review only).
- NEG ecs:DeleteExpressGatewayService implicitDeny
- NEG ec2:DeleteVpc explicitDeny
- NEG ecr:DeleteRepository implicitDeny
- No hosted apply of this blueprint yet. Selection, image build, teardown and the health gate land in follow-up PRs, then a hosted deploy/update/teardown certification.

## Final boundary

- No hosted apply of this blueprint yet. Selection, image build, teardown and the health gate land in follow-up PRs, then a hosted deploy/update/teardown certification.
- Whether ECS Express calls RegisterTaskDefinition, CreateGateway and AssociateGatewayWithCluster as the caller is assumed from the service authorization reference. The session allows them in-region; the live apply will confirm.
- The customer stack must be updated to v12 after merge; v11 roles are reported outdated until then.
