# test615 — Nova proposal envelope and managed-secret repair

Date: 2026-12-01

Execution type: Source implementation and offline validation. No hosted Nova request or customer infrastructure execution has been performed for this PR.

Repository: `Bepoadewale/davdeploy`

Customer repository: Synthetic Nova validation scenario; customer source contents were not retrieved.

Commit: `63931b24a431957c4d6dc00f8283eae7d1c39cd2`

AWS account: `654654474502`

AWS region: `us-east-1`

## Resources created

No cloud resources were created or modified. No customer plan was approved, applied, or destroyed.

## Commands executed

- Reconciled PR #614 as merged, backend `origin/main` at `5b87c57f3b36e5b38bfc2503b562fb5448d13430`, and v69 run `e19340d2-0a8d-4239-90e0-a1094dc4e886`.
- Inspected sanitized diagnostics only; raw Nova output and plan data were not retrieved.
- `PYTHONPATH=apps/api/src /Users/adewale/Projects/davdeploy/.venv-pr399/bin/python -m pytest -q tests/test_terraform_generation.py` — 124 passed.
- `GITHUB_PR_NUMBER=615 make verify PYTHON=/Users/adewale/Projects/davdeploy/.venv-pr399/bin/python VENV=/Users/adewale/Projects/davdeploy/.venv-pr399` — 2,235 passed; Ruff, Actions configuration, OpenAPI snapshot, and Compose syntax passed. One existing Starlette/httpx deprecation warning remains.
- `GITHUB_PR_NUMBER=615 python3 scripts/check_doc_conventions.py` and `git diff --check` — passed.
- Implementation-head PR CI run `46565272929` on `31a60ab560be72057a64aee2fd16e474fbb5b8e7` — all seven checks passed; automated review completed with no findings on that head.
- This documentation-only evidence update requires a fresh final-head CI run; pending.

## Observed result

The v69 run failed with `proposal_invalid` before CodeBuild, provider planning, or saved-plan artifact creation. Safe diagnostics reported `invalid_secret_reference_location` for `aws_iam_role_policy` and `extra_forbidden` at `proposal`. Because raw output was not retained, this PR only unwraps the exact single-field `proposal` envelope; every other shape still reaches strict typed validation. Secret normalization accepts only a placeholder matching the explicit managed-secret binding; arbitrary policy documents remain untouched and rejected where applicable.

## Teardown

No resources were created, so no teardown is required.

## Final boundary

No customer approval, apply, or destroy occurred. Preserve the v69 failed run as audit evidence and keep the customer decision unset.
