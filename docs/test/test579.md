# test579 — Actionable Nova contract and credential feedback

Date: 2026-11-29
Execution type: Synthetic validation/repair tests plus hosted Nova plan-only rerun after release
Customer repository: `Bepoadewale/davdeploy`
Commit: `8dcdcdd8fb3c4242cf7e21e1e81e9e5b93f129ff`
AWS account: `654654474502` (same-account customer isolation)
AWS region: `us-east-1`

## Environment

- PR: #579
- Baseline: `c8c07eb05d6174221cf60d7377c9ce7d41100628` (PR #578)
- Prior hosted v37 run failed before Terraform planning; no artifact or plan
  was produced and its submitted source revision remains unapproved.
- The prior safe diagnostics were a resource-type pattern mismatch and
  credential-like input on `aws_apigatewayv2_integration`.
- Deployed v37 run `4085a1d7-243c-497a-b2fa-dc09b2273929` failed before
  Terraform planning after two attempts/one repair. It produced no plan or
  artifact; estimated token cost was about $0.02282, not measured billing. The
  source revision remains submitted and unapproved.

## Resources created

None by the implementation tests. Hosted plan-only result and any Terraform
artifact will be recorded after merge/deployment. No workload apply is planned
without the user's explicit customer-plan approval.

## Commands executed

- `PYTHONPATH=apps/api/src /Users/adewale/Projects/davdeploy/.venv-pr399/bin/python -m pytest tests/test_terraform_generation.py tests/test_customer_plan_review.py tests/test_nova_plan_runs.py -q` — 174 passed.
- `GITHUB_PR_NUMBER=579 make verify PYTHON=/Users/adewale/Projects/davdeploy/.venv-pr399/bin/python VENV=/Users/adewale/Projects/davdeploy/.venv-pr399` — 2,132 passed; Ruff, Actions configuration, OpenAPI snapshot, and Compose syntax passed.
- `GITHUB_PR_NUMBER=579 python3 scripts/check_doc_conventions.py` and `git diff --check` — passed.
- PR CI run `46212848176` passed all seven checks on head
  `48964443ae8103426fb962aa2d9b64d508a0646f`, including GitHub-hosted
  `local-e2e`. Automated code review on that head completed with no findings.
- No local Compose stack or AWS customer workload was started.

## Observed result

The v38 prompt adds fixed resource-type format guidance and a sanitized
`api_gateway_integration_argument` category. Tests show bounded repair receives
these hints without generated field names or values and preserves trusted
generation context. Validation and plan-access rules are unchanged. All local
verification passes. The PR has no review findings and all seven CI checks
pass; deployment and hosted v38 evidence remain pending.

## Teardown

No test AWS resources or local Compose stack are created by this PR.

## Final boundary

This evidence does not claim customer approval, workload deployment, health,
recovery, destroy, or certification.
