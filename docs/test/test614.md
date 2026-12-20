# test614 — Nova secret-reference and cleanup schema consistency

Date: 2026-12-01

Execution type: Source implementation and offline validation. No hosted Nova request or customer infrastructure execution has been performed for this PR.

Repository: `Bepoadewale/davdeploy`

Customer repository: Synthetic Nova validation scenario; customer source contents were not retrieved.

Commit: `18efeab44adc805fa94b8bd8652ee0320dbddc72`; based on `fc992f6bccac5a2635809894c26a2056e45f6907`.

AWS account: `654654474502`

AWS region: `us-east-1`

## Resources created

No cloud resources were created or modified. No customer plan was approved, applied, or destroyed.

## Commands executed

- Reconciled PR #613 merged state, backend main SHA, open PRs, GitHub Terraform runs, local Terraform monitor, and AWS caller identity.
- Reviewed only safe v68 validation diagnostics and the merged generation contract. Raw Nova output was not retrieved.
- `python -m pytest tests/test_terraform_generation.py -q` — 120 passed.
- `GITHUB_PR_NUMBER=614 make verify PYTHON=/Users/adewale/Projects/davdeploy/.venv-pr399/bin/python VENV=/Users/adewale/Projects/davdeploy/.venv-pr399` — 2,231 passed; Ruff, Actions configuration, OpenAPI snapshot, and Compose syntax passed. One existing Starlette/httpx deprecation warning remains.
- `GITHUB_PR_NUMBER=614 python3 scripts/check_doc_conventions.py` and `git diff --check` — passed.
- GitHub CI/review: pending.

## Observed result

The v68 hosted attempt `5decbc62-d560-47d5-b28a-4959376d940d` failed before artifact staging, CodeBuild, or Terraform. Safe diagnostics reported model-authored secret references in unsupported Lambda/IAM argument locations and `cleanup_required` on assertion shapes where it is forbidden or must be literal true. This PR removes the model-facing contradictions: the schema omits cleanup flags and the typed contract supplies true; secret guidance consistently names the top-level managed binding. Offline success is not proof that Nova generates a valid saved plan. No hosted v69 attempt has been made.

## Teardown

No resources were created, so no teardown is required.

## Final boundary

No customer approval, apply, or destroy occurred. Preserve the v68 failed run as audit evidence and keep this goal's customer decision unset.
