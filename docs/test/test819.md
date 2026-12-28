# test819 — feat: build customer static websites in an isolated, credential-free CodeBuild project

Date: 2026-12-26

Execution type: real AWS execution, as recorded in the PR's verification report

Customer repository: none (a control-plane change)

Commit: `34b98753b19795808264328a2b45945abdb18ec5` (merge of `feat/static-site-builder` into `main`)

AWS account: the control-plane account

AWS region: `us-east-1`

This report was written after the merge from PR #819's verification report; the PR is the primary record.

## Resources created

Recorded in the commands below.

## Commands executed

- `.venv/bin/python -m pytest -q -p no:cacheprovider`: 2890 passed (`tests/test_static_site_build.py` 20, plus `test_static_site_revision_packages_its_site_through_the_isolated_builder`).
- `make lint`, `pyright` (0 errors), `make openapi-check`, `scripts/terraform-validate.sh`: pass.

## Observed result

None. This is new code; the hosted build runs after deploy.

## Teardown

No teardown recorded in the PR.

## Final boundary

- The hosted site build against a real repository runs after deploy.
- Planning a static revision needs the blueprint, which comes in the next PR.
