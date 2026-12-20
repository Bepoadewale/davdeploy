# ticket704

PR: #704
Branch: `fix/lambda-environment-size`

## Problem / goal

Reduce Lambda environment configurations after the protected Terraform apply was rejected because the API, migration, and worker environment maps exceeded AWS's 4 KB limit.

## Current repo state

The API, migration, and worker shared one 70-variable environment map. Terraform measured the previous API and worker maps at 4,153 bytes; migration only needs database connection settings. The previous apply failed before these Lambda updates could complete.

## Research / references used

- Previous protected Terraform apply failure, documented in the active deployment work.
- AWS Lambda environment variable size limit: 4 KB per function.
- Runtime environment reads in `apps/api/src/davdeploy/db.py` and other feature modules.

## Work planned for the PR

- Removed the unused `DAVDEPLOY_ENABLE_NOVA_MODEL` Lambda setting.
- Added Resend, SES, and hosted-certification settings only when their features are configured.
- Gave the migration function a dedicated four-variable database environment.
- Tightened the API and worker Terraform precondition to 4,000 bytes, preserving 96 bytes below AWS's limit.
- Updated regression assertions for the changed environment maps and guard.

## Acceptance criteria

- [x] Migration Lambda receives only the database settings its migration code reads.
- [x] Optional email and certification settings are absent when their features are disabled.
- [x] API and worker have a Terraform size guard below AWS's hard limit.
- [x] Required GitHub Actions checks pass.
- [ ] Protected AWS plan confirms the configured API and worker maps fit; apply and runtime behavior remain unverified.

## Acceptance status

Implementation and required GitHub checks pass. The automated review's alignment-sensitive assertion finding was fixed and covered by the passing CI run. Protected AWS plan and apply remain pending.

## Tests / validation performed

- `terraform -chdir=infrastructure/terraform/serverless-control-plane fmt -check` — passed.
- `git diff --check` — passed.
- `gh pr checks 704 --watch --interval 120` — all required checks passed, including `cloud-contracts`, `docs-conventions`, `local-e2e`, `policy`, `python`, `secrets`, `supply-chain`, and `terraform-security`.
- Regression tests passed in GitHub-hosted CI; local test suites were not run.

## Evidence files produced

- The prior protected Terraform apply run contains the rejection logs and plan artifact.
- No customer workload run was performed by this PR.

## Boundaries

This PR reduces and guards Lambda environment configuration. It does not run a protected AWS apply or claim that the updated configuration is deployed.

## Follow-up work

Use the next protected Terraform plan/apply to verify the actual configured environment byte counts and finish applying the Lambda updates.
