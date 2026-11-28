# test575 — Bounded Nova undeclared reference output feedback

Date: 2026-11-28
Execution type: Synthetic contract tests and local verification only
Customer repository: `Bepoadewale/davdeploy`
Commit: `640e12bf28656cb4af0efb2f24f031284c7529cc` (tested implementation commit)
AWS account: not used for this PR validation
AWS region: not used for this PR validation

## Environment

- Repository: `Bepoadewale/davdeploy`
- PR: #575
- Base: `main` at `a7eb8e0191e60a66ca7e8d99466c8a179da4ca04`
- Prompt changed from v33 to v34.
- Hosted v33 run `c78f0716-3c34-4110-b273-551e6f2eb0d8` failed before Terraform planning with sanitized `unknown_reference_output` feedback. No artifact or workload resources were created.

## Resources created

None. No AWS API or customer workload request was made for this PR's tests.

## Commands executed

- `pytest tests/test_terraform_generation.py tests/test_customer_plan_review.py tests/test_nova_plan_runs.py -q`
- `make verify PYTHON=/Users/adewale/Projects/davdeploy/.venv-pr399/bin/python VENV=/Users/adewale/Projects/davdeploy/.venv-pr399`
- `GITHUB_PR_NUMBER=575 python3 scripts/check_doc_conventions.py`
- `git diff --check`

## Observed result

The focused suites passed 164 tests. Full `make verify` passed 2,122 tests,
Ruff, Actions configuration, OpenAPI, and Compose syntax. Documentation
conventions and diff checks passed. No local Compose stack was started; the
GitHub Actions `local-e2e` check remains the hosted fresh-runner integration
gate.

PR CI run `46185573451` passed all seven checks on the tested implementation
commit. Automated review completed with no findings.

## Change and safety checks

Prompt v34 adds bounded guidance for an undeclared reference output. The
generator derives only fixed resource and value-type categories from the
proposal in memory, and includes no resource IDs, output names, argument paths,
or generated values in repair feedback. Unknown type labels map to `other`.
The strict declared-output check is unchanged, and invalid proposals still fail
closed after bounded repair.

## Teardown

Not applicable; validation created no containers, volumes, networks, or AWS
resources.

## Final boundary

This is synthetic validation evidence, not a successful hosted Nova plan or
customer deployment. Deployment and the fresh v34 hosted plan-only result remain
pending. No customer plan was approved and no customer workload was applied,
destroyed, or certified.
