# ticket655 — make engineering verification evidence traceable

PR: https://github.com/Bepoadewale/davdeploy/pull/655
Branch: `chore/engineering-quality-gates`

## Problem / goal

Make CI-enforced validation and PR evidence explicit for AI agents, engineers, and developers, while documenting existing protections and real repository gaps. Do not duplicate existing checks or claim the separate private frontend is tested here.

## Current repo state

- `.github/workflows/ci.yml` already runs Ruff, pytest, dependency audit, OPA tests, Terraform format/init/validate, Kubernetes rendering, and a fresh-runner integration job.
- `scripts/terraform-validate.sh` validates a fixed allowlist of roots with `terraform`; no TFLint or Checkov job exists.
- Existing state tests cover generated-plan record immutability, Terraform lock recovery, and reclaim/acquisition races.
- The UI lives in a separate private repository; this repository has only a frontend separation contract and static tests.
- `.github/PULL_REQUEST_TEMPLATE.md` requests test and CI results but does not require exact commands, outcomes, log links, or unverified behavior.

## Research / references used

- `.github/workflows/ci.yml`, `scripts/terraform-validate.sh`, `Makefile`, `pyproject.toml`, `.github/PULL_REQUEST_TEMPLATE.md`.
- `tests/test_generated_plan_review.py`, `tests/test_terraform_state.py`, `tests/test_generated_plan_apply.py` and related existing approval/lease tests.
- `docs/DEVELOPMENT_WORKFLOW.md` and root `AGENTS.md`.

## Work planned for the PR

- [x] Add a repository quality-gates map that distinguishes enforced checks from gaps.
- [x] Require a structured PR verification report with commands/outcomes, relevant logs, and unverified behavior; enforce it in pull-request CI.
- [x] Add tested, reusable validation tooling without duplicating state-safety checks.
- [x] Add clean-runner OpenTofu validation, pinned recursive TFLint, and pinned Checkov scanning of deployable Terraform roots; keep fixture exclusion explicit.
- [x] Add a pinned Pyright check for the lifecycle transition core and document its current coverage boundary.
- [x] Remediate the small unused-declaration findings surfaced by TFLint and disable only child-module version-pin rules that root modules own.
- [x] Make Checkov enforce an explicit high-risk positive rule set and record the measured full-default baseline blocker instead of suppressing it.
- [x] Record that browser screenshots and accessibility checks belong to the separate frontend repository.
- [x] Update `AGENTS.md` with concise links/rules instead of copying policy prose.

## Acceptance criteria

- PR verification fields are checked automatically on pull requests and tested for missing, placeholder, and complete reports.
- Existing Terraform, OPA, Python, and state safety checks remain authoritative and are not redundantly run.
- Any new static tool is version-controlled and does not initialize a backend or mutate cloud resources.
- Current vs planned coverage is accurately recorded; frontend separation and unverified checks are clear.
- Required GitHub checks pass; no local test suite or cloud resource mutation is performed for this PR.

## Acceptance status

- `docs/QUALITY_GATES.md` distinguishes existing gates, new gates, their coverage limits, and future gaps.
- New PR report check and tests pass in CI run `47320739929` on implementation head `550ceaa3`.
- First full scan in run `47321758465` found 77 TFLint warnings (68 from version checks on reusable modules; 9 unused declarations) and 225 Checkov failures across 865 passes. Small unused declarations were removed; TFLint now disables only the two child-module version checks. Checkov uses a positive high-risk rule list. Full-default findings include the operations role policy at `terraform-operations-bootstrap/main.tf:563-835` (`CKV_AWS_111`, `CKV_AWS_356`) and remain a separate review item.
- Latest head `81c4acae7517cd804bad418668161daed50946bc` passed all eight GitHub Actions checks in run `47325886159`, including Pyright, OpenTofu validation, TFLint, Checkov, Python, and integration jobs.

## Tests / validation performed

- No local test suite was run; the PR checker tests passed in GitHub Actions.
- Bootstrap commit `e61fabae` and ticket commit `8662d6da` are pushed before the implementation commits.
- `git diff --check` passed before the latest CI run.
- GitHub Actions run `47320739929` passed all seven existing checks on `550ceaa3`; run `47321758465` validated Pyright and the existing suite, but found TFLint and full-default Checkov baseline findings. Run `47323690869` passed Pyright and selected Checkov; its TFLint config-path failure was corrected in `1e909ebf`.
- GitHub Actions run `47324788341` passed 8/8 checks on the exact current head `1e909ebf09ebf702a9a4e9052d6b125959f2473e`.
- GitHub Actions run `47325886159` passed 8/8 checks on the exact current head `81c4acae7517cd804bad418668161daed50946bc`.

## Evidence files produced

- `docs/QUALITY_GATES.md` records current and planned coverage.
- `.github/PULL_REQUEST_TEMPLATE.md` records the required report format.
- `scripts/check_pr_verification.py` enforces non-empty report fields on PR events.
- `tests/test_check_pr_verification.py` covers missing, placeholder, and complete reports.

## Boundaries

No cloud apply/destroy, customer workload operation, credentials, customer data, or changes to the active Nova feature branch. Do not infer that the private frontend has coverage from this repository.

## Follow-up work

- Expand Pyright to more backend modules after collecting and resolving baseline findings in focused batches.
