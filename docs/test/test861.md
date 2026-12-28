# test861 — feat(nova): run a container on a virtual machine (aws-ec2-managed blueprint)

Date: 2026-12-26

Execution type: real AWS execution, as recorded in the PR's verification report

Customer repository: none (a control-plane change)

Commit: `b73468704fab9fd9ae6a54c1de30f2a9c18251c4` (merge of `feat/vm-blueprint` into `main`)

AWS account: the control-plane account

AWS region: `us-east-1`

This report was written after the merge from PR #861's verification report; the PR is the primary record.

## Resources created

- The hosted deploy, which needs this PR deployed and the template published.

## Commands executed

- `.venv/bin/python -m pytest -q`: 3155 passed.
- `make lint` is clean, and `make openapi-check` matches.
- Local replay (`plan_vm.py`): `PLAN OK`. The policy findings are `ecr_force_delete_pilot_review`, `vm_origin_http_review` and `vm_public_address_review`, all review. `PRICING COMPLETE 1268 2411`.

## Observed result

- IAM `simulate-custom-policy` with the role, container and VM ceilings: 0 denials across 25 probes. A foreign instance profile, a key pair and an untagged terminate are explicitDeny; PassRole of the ECS execution role to EC2 is implicitDeny.

## Teardown

- Health gate and teardown support the VM.
- [ ] Hosted deploy and teardown
- Local replay (`plan_vm.py`): `PLAN OK`. The policy findings are `ecr_force_delete_pilot_review`, `vm_origin_http_review` and `vm_public_address_review`, all review. `PRICING COMPLETE 1268 2411`.

## Final boundary

- The hosted deploy, which needs this PR deployed and the template published.
