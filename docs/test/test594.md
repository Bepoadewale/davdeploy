# test594 — Safe Terraform local-name normalization

Date: 2026-11-30

Execution type: Local regression tests and hosted Nova plan-only diagnosis. No
customer workload infrastructure was applied.

Repository: `Bepoadewale/davdeploy`

Customer repository: Synthetic Nova validation workspace; source contents were
not retrieved.

Commit: Implementation pending; deployed baseline is PR #593 merge
`d839738f084b15c67530d378daf6a69d453702f0`.

AWS account: `654654474502`

AWS region: `us-east-1`

## Resources created

None by this PR. Hosted v51 failed before CodeBuild/Terraform and produced no
artifact or customer workload resources.

## Commands executed

- Read-only authenticated run detail for
  `59886877-3ae3-430f-a7b5-1dca2af35dbf`; only allowlisted validation
  diagnostics were retrieved.
- Focused normalization, generation, run, and review suites:
  `PYTHONPATH=apps/api/src /Users/adewale/Projects/davdeploy/.venv-pr399/bin/python -m pytest tests/test_nova_resource_name_normalization.py tests/test_terraform_generation.py tests/test_nova_plan_runs.py tests/test_customer_plan_review.py -q`
  — 201 passed, one existing Starlette deprecation warning.
- Full verification:
  `GITHUB_PR_NUMBER=594 make verify PYTHON=/Users/adewale/Projects/davdeploy/.venv-pr399/bin/python VENV=/Users/adewale/Projects/davdeploy/.venv-pr399`
  — 2,170 passed; Ruff, Actions configuration, OpenAPI snapshot, and Compose
  configuration passed.
- `GITHUB_PR_NUMBER=594 /Users/adewale/Projects/davdeploy/.venv-pr399/bin/python scripts/check_doc_conventions.py`
  — passed.
- `git diff --check` — passed.

## Observed result

Hosted v51 failed with `NOVA_GENERATION_FAILED` / `proposal_invalid`. It used
two attempts and one repair, and returned three safe
`string_pattern_mismatch` issues on `resources[*].name`. Estimated cost was
unavailable. No raw proposal, artifact, CodeBuild result, Terraform plan, or
workload resource was retrieved or created.

## Teardown

None required; no workload resources were created.

## Final boundary

This diagnostic run does not prove a valid costed plan, customer approval,
deployment, lifecycle behavior, GPU readiness, or certification. The next
hosted run must remain plan-only and unapproved.
