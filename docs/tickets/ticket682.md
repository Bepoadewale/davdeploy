# ticket682 — declare S3 backends for the pilot and serverless API roots

PR: https://github.com/Bepoadewale/davdeploy/pull/682
Branch: `fix/terraform-backend-blocks`

## Problem / goal

`scripts/pilot-cloud.sh` (also run by the `cloud-pilot` workflow) and `scripts/customer-workload-serverless-api.sh` pass S3 `-backend-config` flags to `terraform init`, but `infrastructure/terraform/pilot` and `infrastructure/terraform/customer-workload-serverless-api` declare no `backend` block. Terraform then warns "Missing backend configuration" and keeps state on the runner's local disk. On a GitHub runner or CodeBuild host that state disappears with the runner, so a later `destroy` or cleanup check could not find what an `apply` created.

Goal: both roots use the S3 backend their runners configure, and a test prevents a new root from silently falling back to local state.

## Current repo state

- `main` at `d2bbc89`.
- `cloud-pilot.yml` has no recorded runs. The serverless API evidence files (`docs/test/test275.md`, `test300.md`, `test302.md`) record local, fixture and static runs only, so no lost remote state is known.
- Roots without a backend block: `bootstrap`, `customer-workload-ecs-express-pilot`, `customer-workload-serverless-api`, `pilot`, `module-validation/batch-private-endpoints`, `renderers/app-runner-plan`.

## Research / references used

- Local code: `scripts/pilot-cloud.sh`, `scripts/customer-workload-serverless-api.sh`, `scripts/terraform-validate.sh`, `.github/workflows/cloud-pilot.yml`, root READMEs.
- Local Terraform behaviour check: `terraform init -backend-config=bucket=example` in a root with no backend block prints "Missing backend configuration … -backend-config was used without a backend block" and uses local state.
- External documentation: [Terraform partial backend configuration](https://developer.hashicorp.com/terraform/language/backend#partial-configuration).

## Work planned for the PR

- Add `backend "s3" {}` (partial configuration) to `pilot` and `customer-workload-serverless-api`.
- Add `tests/test_terraform_backends.py`: every root in `scripts/terraform-validate.sh` declares a backend unless it is in an explicit local-or-plan-only list, that list really has no backend, and both runners' roots declare one.

## Acceptance criteria

- [x] Both roots declare an S3 backend, so their runners' `-backend-config` flags take effect.
- [x] `terraform fmt -check -recursive` passes, and both roots pass `init -backend=false` and `validate`.
- [x] A new root without a backend fails the test unless it is added to the documented list.
- [ ] PR-head CI passes, including `cloud-contracts` (Terraform and OpenTofu validation, tflint).

## Acceptance status

- Met: backend blocks, tests, local Terraform validation.
- Pending: PR-head CI.

## Tests / validation performed

- `.venv/bin/python -m pytest -q tests/test_terraform_backends.py` — 3 passed.
- `terraform fmt -check -recursive infrastructure/terraform` — passed.
- `terraform -chdir=infrastructure/terraform/pilot init -backend=false && validate` — valid.
- `terraform -chdir=infrastructure/terraform/customer-workload-serverless-api init -backend=false && validate` — valid.

## Evidence files produced

- `docs/tickets/ticket682.md`

## Boundaries

Configuration only. No `terraform init` against S3, plan, apply or AWS call. Runners already pass the bucket, key, lock table and region, so no runner change is needed.

## Follow-up work

- `infrastructure/terraform/module-validation/serverless-api` already fails `terraform validate` on `main` because it does not pass the now-required `project_id`. It is not part of CI. It now also warns that the child module's backend is ignored, which is expected for a module wrapper.
