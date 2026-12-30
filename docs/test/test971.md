# test971 — Release 1 ownership-tag hosted-plan failure

## Run classification

- Baseline: real hosted DavDeploy plan-generation request; no customer Terraform apply.
- Change validation: hosted GitHub CI only; no local test suite.

## Baseline evidence

- Hosted run: `94f1f995-0250-45d7-be0b-8570e567a874`.
- Project: `fitness-backend-hosted-container` (`df9da216-8e52-47c5-85ca-7cb3b011639c`).
- Failure: `TERRAFORM_PLAN_REJECTED`; detail `proposal failed pinned AWS provider schema validation or ownership validation [PlanOwnershipError]`.
- CodeBuild build: `davdeploy-nova-plan-only:37bfa99c-13e5-4c09-a439-23161f055dd1`.
- Root cause: proposal supplied `davdeployworkspace=spoofed`; trusted ownership validation rejected all reserved-key proposals.
- Plan remained unapproved. No customer infrastructure was created.

## Change evidence

The code now removes proposal-supplied reserved ownership keys case-insensitively and overlays trusted values. A regression covers lowercase and mixed-case forged keys while preserving a customer tag. Hosted CI and protected-release evidence are pending. This PR does not approve or apply a customer plan.
