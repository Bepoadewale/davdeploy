# ticket693 — set hosted mode in the Kubernetes manifest and fix the serverless validation wrapper

PR: https://github.com/Bepoadewale/davdeploy/pull/693
Branch: `fix/k8s-hosted-mode-and-serverless-wrapper`

## Problem / goal

- `infrastructure/kubernetes/base/deployment.yaml` did not set `DAVDEPLOY_HOSTED_MODE`. Since PR #681, local fixture login needs an explicit opt-in, but hosted mode is still what makes missing OIDC settings fail at the hosted checks. The manifest is rendered in CI but has never been applied.
- `infrastructure/terraform/module-validation/serverless-api` (the PR #268 certification wrapper) has failed `terraform validate` since `fdd9e6c` (2026-11-03) made `project_id` required on the serverless API root. It was not in CI, so nothing noticed.

## Current repo state

- `main` at `464c606`.

## Research / references used

- Local code: the manifest, the wrapper, `customer-workload-serverless-api/variables.tf`, `scripts/terraform-validate.sh`; `git log -S` to date the break.

## Work planned for the PR

- Set `DAVDEPLOY_HOSTED_MODE: "true"` on the API container, with a test that it stays set and that the local fixture opt-in is absent.
- Pass `project_id = var.test_id` in the wrapper.
- Add the wrapper to `scripts/terraform-validate.sh`, so CI validates it with Terraform and OpenTofu, and to the root lists in `tests/test_terraform_backends.py` and `tests/test_terraform_validation.py`.

## Acceptance criteria

- [x] The rendered manifest sets hosted mode (`kubectl kustomize` checked).
- [x] The wrapper passes `terraform validate`. Its only warning is that the module's backend block is ignored, which is expected for a wrapper.
- [x] CI now validates the wrapper.
- [ ] PR-head CI passes.

## Acceptance status

- Met: verified locally.
- Pending: PR-head CI.

## Tests / validation performed

- `bash scripts/terraform-validate.sh` — passed, including the wrapper.
- `kubectl kustomize infrastructure/kubernetes/base` — renders `DAVDEPLOY_HOSTED_MODE: "true"`.
- `.venv/bin/python -m pytest -q tests/test_kubernetes_manifest.py tests/test_terraform_backends.py` — 4 passed.
- First PR CI run failed `tests/test_terraform_validation.py`, which lists the validated roots; the wrapper is now in that list and `.venv/bin/python -m pytest -q` passes in full.

## Evidence files produced

- `docs/tickets/ticket693.md`

## Boundaries

Configuration and tests only. Nothing is applied to a cluster or AWS.

## Follow-up work

None.
