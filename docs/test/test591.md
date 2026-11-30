# test591 — Nova prompt-version tracking

Date: 2026-11-30

Execution type: Prompt version correction and local regression validation;
hosted v49 evidence is pending. No customer workload resources were created.

Repository: `Bepoadewale/davdeploy`

Customer repository: Synthetic Nova validation workspace; source contents were
not retrieved.

Deployed baseline: PR #590 merge
`7c95fdab0b4cf85af9d36497ad310c4891a6b88b`.

Commit: `cb4b8f95` — `fix(nova): version empty-list prompt v49`.

AWS account: `654654474502`

AWS region: `us-east-1`

## Resources created

None. This change only versions the deployed prompt and its regression tests.

## Commands executed

- Read-only source review of prompt-version references.
- `PYTHONPATH=apps/api/src /Users/adewale/Projects/davdeploy/.venv-pr399/bin/python -m pytest tests/test_terraform_generation.py tests/test_nova_plan_runs.py tests/test_customer_plan_review.py -q`: 186 passed.
- `GITHUB_PR_NUMBER=591 make verify PYTHON=/Users/adewale/Projects/davdeploy/.venv-pr399/bin/python VENV=/Users/adewale/Projects/davdeploy/.venv-pr399`: 2,147 passed; Ruff, Actions configuration, OpenAPI, and Compose syntax passed.
- `GITHUB_PR_NUMBER=591 /Users/adewale/Projects/davdeploy/.venv-pr399/bin/python scripts/check_doc_conventions.py` and `git diff --check`: passed.

## Observed result

PR #590 deployed its empty-resource feedback while retaining the v48 prompt
version identifier. The next hosted Nova attempt is postponed until this
version-only correction is deployed, so the run can be attributed to v49.

## Validation

- Focused generation/plan-run/review tests: 186 passed.
- Full `make verify`: 2,147 passed; Ruff, Actions configuration, OpenAPI
  snapshot, and Compose syntax passed.
- Docs conventions and `git diff --check`: passed.
- Final-head GitHub CI and review: pending.
- Protected deployment and one fresh unapproved v49 plan-only attempt:
  pending.

## Teardown

None required; no cloud workload was created.

## Final boundary

This change does not prove a valid plan, customer deployment, lifecycle,
recovery, destroy, or GPU certification. Never include raw proposals, plan or
state values, credentials, or signed URLs.
