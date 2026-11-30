# test596 — Preserve plan-access field feedback

Date: 2026-11-30

Execution type: Hosted Nova plan-only failure diagnosis and local regression
tests. No customer infrastructure execution occurred.

Customer repository: Synthetic Nova validation workspace; source contents were
not retrieved.

Commit: Hosted baseline `93221352a7d89511744cc8f54d96a0fa20ceb6c9`; PR
implementation commit pending.

AWS account: `654654474502`

AWS region: `us-east-1`

## Resources created

None by the hosted v53 run `a691c986-0425-446e-957a-6d0f401666c2`. Generation
failed before CodeBuild/Terraform; there was no plan artifact or customer
workload resource.

## Commands executed

- Authenticated CLI read of the submitted revision and safe plan-run details;
  only diagnostic field names, fixed codes, and bounded usage fields were
  printed.
- `PYTHONPATH=apps/api/src /Users/adewale/Projects/davdeploy/.venv-pr399/bin/python -m pytest tests/test_terraform_generation.py tests/test_nova_plan_runs.py tests/test_customer_plan_review.py -q`
  — 191 passed, one existing Starlette deprecation warning.
- `GITHUB_PR_NUMBER=596 make verify PYTHON=/Users/adewale/Projects/davdeploy/.venv-pr399/bin/python VENV=/Users/adewale/Projects/davdeploy/.venv-pr399`
  — 2,172 passed; Ruff, Actions configuration, OpenAPI snapshot, and Compose
  syntax passed. No local Compose services were started.
- `GITHUB_PR_NUMBER=596 python3 scripts/check_doc_conventions.py` and
  `git diff --check` — passed.
- Implementation commit `ed152260775cdae1cd6b58a0cb2ceb576955a699` passed all
  seven checks in GitHub Actions run `46372363386`; automated review found no
  issues on that commit.

## Observed result

Hosted v53 failed with `NOVA_GENERATION_FAILED` / `plan_access_profile_mismatch`,
two attempts, 18,453 input tokens, 3,397 output tokens, 15,044 ms, and
unavailable cost. The persisted `validation_feedback` list was empty, so the
exact rejected field is not available. The run was unapproved and plan-only.

## Teardown

None required; no workload resources were created.

## Final boundary

This failure does not establish a valid costed plan, customer approval,
deployment, lifecycle behavior, GPU readiness, or certification. No customer
plan approval or apply occurred.
