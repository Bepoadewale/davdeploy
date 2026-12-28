# test870 — fix(nova): the plan role reads a live VM's launch-template tag

Date: 2026-12-26

Execution type: real AWS execution, as recorded in the PR's verification report

Customer repository: none (a control-plane change)

Commit: `6438cc1a1e4a6fa01bd1abb86ab1c1630a7aa37e` (merge of `fix/vm-plan-describe-tags` into `main`)

AWS account: the control-plane account

AWS region: `us-east-1`

This report was written after the merge from PR #870's verification report; the PR is the primary record.

## Resources created

Recorded in the commands below.

## Commands executed

- `.venv/bin/python -m pytest -q`: 3182 passed. `make lint` is clean.

## Observed result

- Build ababdcc0: `failure_code=TERRAFORM_PLAN_REJECTED. failure_detail=Terraform plan failed with exit code 1`.
- CloudTrail 17:23:04: `davdeployPlan-… is not authorized to perform: ec2:DescribeTags with an explicit deny in an identity-based policy`, filter `aws:ec2launchtemplate:id`.

## Teardown

- The VM is now APPLIED_HEALTHY (`/healthz` 200 through CloudFront), but its teardown plan failed with `TERRAFORM_PLAN_REJECTED`.
- [x] Local replay of hosted build ababdcc0 with admin credentials and the real state: the destroy plan succeeds (`PRICING COMPLETE 0 0`)
- [ ] Publish, then hosted teardown
- The hosted teardown follows publish.

## Final boundary

- The hosted teardown follows publish.
