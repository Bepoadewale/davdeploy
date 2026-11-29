# test580 — Actionable Lambda secret-reference repair feedback

Date: 2026-11-29
Execution type: Synthetic validation/repair tests plus hosted Nova plan-only rerun after release
Customer repository: `Bepoadewale/davdeploy`
Commit: `3ef464fc8cc57c47c89d0c8ab16d556e5ae4cdb4`
AWS account: `654654474502` (same-account customer isolation)
AWS region: `us-east-1`

## Environment

- PR: #580
- Baseline/deployed commit: `dc885d907742994d6dea6ae44ea771381d0835b1` (PR #579)
- Hosted v38 run `352e50b5-4151-4fea-8950-21b5f7c84976` failed before
  Terraform planning with a sanitized Lambda `secret_field` diagnostic after
  two attempts/one repair. No plan or artifact exists; the source revision
  remains submitted and unapproved.
- Estimated token cost from published Nova 2 Lite rates is about `$0.020228`,
  not measured billing.

## Resources created

None by the implementation tests. A hosted plan-only rerun will be recorded
after release. No workload apply is planned without the user's explicit
customer-plan approval.

## Commands executed

- `PYTHONPATH=apps/api/src /Users/adewale/Projects/davdeploy/.venv-pr399/bin/python -m pytest tests/test_terraform_generation.py tests/test_customer_plan_review.py tests/test_nova_plan_runs.py -q` — 174 passed.
- `GITHUB_PR_NUMBER=580 make verify PYTHON=/Users/adewale/Projects/davdeploy/.venv-pr399/bin/python VENV=/Users/adewale/Projects/davdeploy/.venv-pr399` — 2,132 passed; Ruff, Actions configuration, OpenAPI snapshot, and Compose syntax passed.
- `GITHUB_PR_NUMBER=580 python3 scripts/check_doc_conventions.py` and `git diff --check` — passed.
- PR CI run `46215698481` passed all seven checks on head
  `52d4931a95e7003d976d5471bdbedc2ea314ba6d`, including GitHub-hosted
  `local-e2e`. Automated code review on that head completed with no findings.
- Final evidence-head CI run `46216083232` passed all seven checks on
  `b591ce7445cd77281825686f0b3285ef1b8277e6`, including GitHub-hosted
  `local-e2e`.
- No local Compose stack or AWS customer workload was started.

## Observed result

The v39 prompt makes the supported RDS managed-secret output and Lambda typed
reference explicit in the sanitized environment-location feedback, and tells
Nova to report a limitation for unsupported secret requirements. Focused and
full local verification pass. PR review has no findings and all seven CI checks
pass; deployment and hosted v39 result remain pending.

## Teardown

No test AWS resources or local Compose stack are created by this PR.

## Final boundary

This evidence does not claim customer approval, workload deployment, health,
recovery, destroy, or certification.
