# test829 — Let customers' Nova plan and apply builds run side by side

Date: 2026-12-26

Execution type: real AWS execution, as recorded in the PR's verification report

Customer repository: none (a control-plane change)

Commit: `2c35acba1ac95d68a9c69a39a180d9f9c6b38458` (merge of `fix/codebuild-concurrency` into `main`)

AWS account: the control-plane account

AWS region: `us-east-1`

This report was written after the merge from PR #829's verification report; the PR is the primary record.

## Resources created

- `retry-dispatch` then re-queued the apply, and it reached `APPLIED_HEALTHY`.

## Commands executed

- `PATH=../tf1147:$PATH scripts/terraform-validate.sh`: valid.
- `terraform fmt -check`: clean.
- `.venv/bin/python -m pytest -q -p no:cacheprovider`: 2954 passed.

## Observed result

- Live apply `bad7d837-…` ended `APPLY_BUILD_OUTCOME_UNCERTAIN` three seconds after approval, while `davdeploy-nova-saved-plan-apply:b631e2a2-…` was `IN_PROGRESS`.
- `concurrentBuildLimit` on the project was `1`. The account quota for Linux/Small builds is `15`.
- `retry-dispatch` then re-queued the apply, and it reached `APPLIED_HEALTHY`.

## Teardown

No teardown recorded in the PR.

## Final boundary

Two concurrent hosted applies after this deploy.
