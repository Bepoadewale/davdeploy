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
- [x] Protected AWS plan confirms the configured API and worker maps fit; apply and Lambda configuration were verified.

## Acceptance status

Implementation, required GitHub checks, and deployment pass. PR #704 was merged as `62cc8e8`. The protected apply completed under run `50622887362`; the API and worker each have 58 variables totaling 3,660 key/value bytes, and migration has four variables totaling 274 bytes. All three functions are Active with successful updates. The automated review's alignment-sensitive assertion finding was fixed and covered by CI.

## Tests / validation performed

- `terraform -chdir=infrastructure/terraform/serverless-control-plane fmt -check` — passed.
- `git diff --check` — passed.
- `gh pr checks 704 --watch --interval 120` — all required checks passed, including `cloud-contracts`, `docs-conventions`, `local-e2e`, `policy`, `python`, `secrets`, `supply-chain`, and `terraform-security`.
- Regression tests passed in GitHub-hosted CI; local test suites were not run.
- `gh run watch 50618498146 --interval 120 --exit-status --compact` — protected plan passed; size preconditions passed.
- `gh run watch 50622887362 --interval 120 --exit-status --compact` — protected apply and database migration verification passed.
- AWS `lambda get-function-configuration` read-only checks — API 3,660 bytes, migration 274 bytes, worker 3,660 bytes; every function Active and update Successful.

## Evidence files produced

- Apply runs `50618774049` (initial permission rejection) and `50622887362` (successful completion); plan run `50618498146` and final verification plan run `50622388354`.
- No customer workload run was performed by this PR.

## Boundaries

This PR reduces and guards Lambda environment configuration. It does not run a protected AWS apply or claim that the updated configuration is deployed.

## Follow-up work

The environment-size fix is deployed and verified. Continue the separate customer workload acceptance gates when appropriate.
