# test576 — Bounded Nova plan-access profile feedback

Date: 2026-11-28
Execution type: Synthetic contract tests and local verification only
Customer repository: `Bepoadewale/davdeploy`
Commit: `3099475648e2824e799c701aee8d49eac20f2267` (tested implementation commit)
AWS account: not used for this PR validation
AWS region: not used for this PR validation

## Environment

- Repository: `Bepoadewale/davdeploy`
- PR: #576
- Base: `main` at `354ccb495cac9e8278dbfe3a710c1e5758f325ca`
- Prior hosted v34 run `48fce3ca-9a62-4a89-b2fd-2aa790bcac9e` failed before
  Terraform planning; no plan artifact or workload resources were created.

## Resources created

None. No AWS API or customer workload request was made for this PR's tests.

## Commands executed

- `pytest tests/test_terraform_generation.py tests/test_nova_plan_runs.py tests/test_customer_plan_review.py -q`
- `make verify PYTHON=/Users/adewale/Projects/davdeploy/.venv-pr399/bin/python VENV=/Users/adewale/Projects/davdeploy/.venv-pr399`
- `GITHUB_PR_NUMBER=576 python3 scripts/check_doc_conventions.py`
- `git diff --check`

## Observed result

The focused suites passed 165 tests. Full `make verify` passed 2,123 tests,
Ruff, Actions configuration, OpenAPI, and Compose syntax. Documentation
conventions and diff checks passed. No local Compose stack was started; the
fresh-runner `local-e2e` integration gate will run in GitHub Actions.

PR CI run `46188560168` passed all seven checks on head
`167a49f5e8ed209473ce8307527e764e2a0071bd`. Automated review completed with no
findings.

## Teardown

Not applicable; validation creates no cloud or local container resources.

## Final boundary

This is synthetic validation evidence, not a successful hosted Nova plan or
customer deployment. Deployment and the fresh v35 hosted plan-only result
remain pending. No customer plan was approved and no workload was applied,
destroyed, or certified.
