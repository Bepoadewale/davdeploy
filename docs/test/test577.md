# test577 — Bounded Nova credential-location feedback

Date: 2026-11-28
Execution type: Synthetic contract tests and local verification only
Customer repository: `Bepoadewale/davdeploy`
Commit: `cb57c54e895be9b6790d1e2ed5a306e8625a4e94` (tested implementation commit)
AWS account: not used for this PR validation
AWS region: not used for this PR validation

## Environment

- Repository: `Bepoadewale/davdeploy`
- PR: #577
- Base: `main` at `8e50bb88b70f3885bc7b7fc02a3d36c1604e2b32`
- Hosted v35 run `651064e2-fb9e-437c-877b-bd530373d418` failed before Terraform
  planning with sanitized `credential_value`; no artifact or workload resources
  were created.

## Resources created

None. No AWS API or customer workload request was made for this PR's tests.

## Commands executed

- `pytest tests/test_terraform_generation.py tests/test_nova_plan_runs.py tests/test_customer_plan_review.py -q`
- `make verify PYTHON=/Users/adewale/Projects/davdeploy/.venv-pr399/bin/python VENV=/Users/adewale/Projects/davdeploy/.venv-pr399`
- `GITHUB_PR_NUMBER=577 python3 scripts/check_doc_conventions.py`
- `git diff --check`

## Observed result

The focused suites passed 166 tests. Full `make verify` passed 2,124 tests,
Ruff, Actions configuration, OpenAPI, and Compose syntax. Documentation
conventions and diff checks passed. No local Compose stack was started; the
fresh-runner `local-e2e` integration gate will run in GitHub Actions.

PR CI run `46192450397` passed all seven checks on implementation commit
`cb57c54e895be9b6790d1e2ed5a306e8625a4e94`. Automated review found a P2 issue
where a multi-Lambda proposal could classify the wrong Lambda. The sanitizer
now uses the in-memory Pydantic resource index; a regression test verifies that
a valid earlier Lambda does not mask the credential location on the failing
Lambda. This change exposes no index, resource ID, field name, or value in
feedback. Follow-up automated review on `cb57c54` found no further issues.

## Teardown

Not applicable; validation creates no cloud or local container resources.

## Final boundary

This is synthetic validation evidence, not a successful hosted Nova plan or
customer deployment. Review, required CI, deployment, and the fresh v36 hosted
plan-only result remain pending. No customer plan was approved and no workload
was applied, destroyed, or certified.
