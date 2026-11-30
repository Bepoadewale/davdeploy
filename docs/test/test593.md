# test593 — Safe feedback for omitted resource outputs

Date: 2026-11-30

Execution type: Local regression tests and hosted plan-only diagnosis. No
customer workload infrastructure was applied.

Repository: `Bepoadewale/davdeploy`

Customer repository: Synthetic Nova validation workspace; source contents were
not retrieved.

Commit: PR #592 deployed baseline
`792aebd21a1db4cd9eda4b048668fadabdf3a992`; PR #593 commit pending.

AWS account: `654654474502`

AWS region: `us-east-1`

Deployed baseline: PR #592 merge
`792aebd21a1db4cd9eda4b048668fadabdf3a992`.

Hosted v50 run: `bf975284-a236-4b86-8a50-7184495d7ce1`.

## Resources created

None by this PR. The v50 run failed before CodeBuild/Terraform and created no
saved-plan artifact or workload resources.

## Observed hosted diagnostics

- Run state: `FAILED`; error code `NOVA_GENERATION_FAILED`.
- Sanitized failure: `proposal_invalid` / `unknown_reference_output`.
- Prompt `terraform-nova2-contract-v50`; two attempts, one repair; 18,363
  input tokens, 3,818 output tokens, 15,998 ms; reported cost unavailable.
- The API returned only fixed code/field/issue/guidance. It did not return
  resource categories or any proposal contents.
- No plan artifact, CodeBuild execution, Terraform plan, approval, or customer
  workload operation occurred.

## Commands executed

- Authenticated read-only `GET /api/v1/me` and
  `GET /api/v1/generated-plan-runs/bf975284-a236-4b86-8a50-7184495d7ce1`;
  only bounded diagnostics and run status were printed.
- `PYTHONPATH=apps/api/src /Users/adewale/Projects/davdeploy/.venv-pr399/bin/python -m pytest tests/test_terraform_generation.py tests/test_nova_plan_runs.py tests/test_customer_plan_review.py -q`
  — 188 passed, one existing Starlette deprecation warning.
- `GITHUB_PR_NUMBER=593 make verify PYTHON=/Users/adewale/Projects/davdeploy/.venv-pr399/bin/python VENV=/Users/adewale/Projects/davdeploy/.venv-pr399`
  — 2,157 passed; Ruff, Actions configuration, OpenAPI snapshot, and Compose
  configuration passed.
- `GITHUB_PR_NUMBER=593 /Users/adewale/Projects/davdeploy/.venv-pr399/bin/python scripts/check_doc_conventions.py`
  — passed.
- `git diff --check` — passed.

## Source diagnosis

The contract permits `outputs` to be omitted and defaults it to an empty tuple.
The sanitizer's raw-input traversal previously required an explicit list, so
that valid shape yielded no safe categories. A focused regression now models
the omitted field and checks that target/consumer/type categories and
provider-schema-bounded guidance reach the repair attempt without exposing
resource IDs, output names, or argument keys. This identifies the source-level
diagnostic gap; the hosted model proposal itself was not retrieved.

## Observed result

The read-only hosted response confirms the v50 run is terminal and has no
artifact. The new focused regression verifies the omitted-outputs case gets
safe categories and fixed guidance while raw identifiers stay out of the
repair payload. Full hosted v51 verification remains pending deployment.

## Commands and results

Pending. Add exact focused/full verification commands and results before merge.

## Teardown

None required; no workload resources were created.

## Final boundary

This is a diagnostic feedback fix, not a valid plan, approval, customer
deployment, lifecycle proof, GPU certification, or evidence of live pricing.

## Remaining verification

- Final-head CI and review.
- Protected exact-SHA deployment, migrations, health, and release package
  identity.
- One fresh v51 plan-only run from a new submitted revision, with no approval
  or apply.
- Inspect any resulting artifact for required storage, relational database,
  asynchronous processing, live regional pricing, and policy. A valid artifact
  alone does not establish the complete customer deployment lifecycle.
