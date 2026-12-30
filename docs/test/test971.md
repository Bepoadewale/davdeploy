# test971 — Release 1 ownership-tag hosted-plan failure

Date: 2026-12-30
Execution type: Baseline real hosted DavDeploy plan-generation request; no customer Terraform apply. Code validation uses hosted GitHub CI only.
Customer repository: `fitness-backend-hosted-container`
Commit: `29d2f698-bbf7-476f-a045-8c0b43b0867b` (submitted revision); code repair is in PR #971.
AWS account: `381491967415`
AWS region: `us-east-1`

## Resources created

None. The saved plan request remained unapproved; no customer infrastructure was created.

## Commands executed

The baseline plan-generation run was initiated through DavDeploy. Its exact original API command is not retained in the run record. The encrypted proposal was inspected in memory; no proposal contents or secrets were written to this evidence file. Hosted CI is the validation path for the code repair.

## Observed result

- Hosted run: `94f1f995-0250-45d7-be0b-8570e567a874`.
- Failure: `TERRAFORM_PLAN_REJECTED`; detail `proposal failed pinned AWS provider schema validation or ownership validation [PlanOwnershipError]`.
- CodeBuild build: `davdeploy-nova-plan-only:37bfa99c-13e5-4c09-a439-23161f055dd1`.
- Root cause: proposal supplied `davdeployworkspace=spoofed`; trusted ownership validation rejected all reserved-key proposals.
- The code now filters proposal-supplied reserved ownership keys case-insensitively and overlays trusted values. A regression covers lowercase and mixed-case forged keys while preserving a customer tag. Final hosted CI is pending.

## Teardown

No resources were created, so no teardown was required.

## Final boundary

No customer plan was approved or applied. The saved plan must remain unapproved until its complete Terraform actions, price, security findings, provider schema, ownership manifest and permission evidence are reviewed.
