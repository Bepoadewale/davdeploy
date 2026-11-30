# test592 — Provider-backed API Gateway ID output normalization

Date: 2026-11-30

Execution type: Hosted Nova plan-only diagnosis plus local regression tests. No
customer workload infrastructure was applied.

Repository: `Bepoadewale/davdeploy`

Deployed baseline: PR #591 merge
`38fa0450a906f0778b62625f594e98ebe46d21b2`; v49 release apply
`46335525689` succeeded.

Customer repository: public `Bepoadewale/fitness-backend`.

Commit: `319008b2a4f2a62d0cff34e57194725a37a3f3b5`.

AWS account: `654654474502`

AWS region: `us-east-1`.

Review revision: `2a344595-688f-43c6-805f-eaa3b3524929`, digest
`fd5fe3df754750cbb62ab06c4d41c125d0aa3c12bb7304917f5ed3905f272d14`.
It is `SUBMITTED`, decision unset, and `UNEXECUTED_APPROVAL_ONLY`.

Hosted v49 run: `151c5d9b-8ceb-47b7-b886-1454c8d4b07d`.

## Resources created

No customer AWS workload resources, Terraform artifact, or CodeBuild run. The
API recorded a review-only architecture plan and submitted customer review; no
approval or apply was made. The architecture estimate is fixture-based, not
live regional pricing, and its selected architecture omits requested storage,
relational data, and jobs, so it is not an acceptable customer plan.

## Commands executed

- Protected apply `46335525689`: succeeded for exact merge SHA; saved-plan
  verification and migrations passed.
- `https://api.davdeploy.tech/healthz`: `{"status":"ok","product":"davdeploy"}`.
- All six DavDeploy Lambda functions are Active/Successful; their code hashes
  match the release ZIP for exact merge SHA `38fa0450`.
- Safe hosted-run diagnostics: `FAILED` / `NOVA_GENERATION_FAILED`, prompt
  `terraform-nova2-contract-v49`, Nova 2 Lite, 2 attempts/1 repair, 18,553
  input and 4,622 output tokens, 25,909 ms, estimated cost unavailable. The
  sanitized issue is `unknown_reference_output`, target and consumer category
  `api`, reference type category `resource_name`, and no matching declared
  output category. No artifact or Terraform plan resulted.
- Focused tests:
  `PYTHONPATH=apps/api/src /Users/adewale/Projects/davdeploy/.venv-pr399/bin/python -m pytest tests/test_nova_api_gateway_id_normalization.py tests/test_terraform_generation.py tests/test_nova_plan_runs.py tests/test_customer_plan_review.py -q`
  — 195 passed, one existing Starlette deprecation warning.
- Full `make verify`: 2,156 passed; Ruff, Actions configuration, OpenAPI, and
  Compose syntax passed.
- `GITHUB_PR_NUMBER=592 /Users/adewale/Projects/davdeploy/.venv-pr399/bin/python scripts/check_doc_conventions.py` and `git diff --check`: passed.
- Implementation-head CI run `46338202731` passed all seven checks on commit
  `1b29f291`; automated review is pending.
- Final-head CI/review, protected v50 deployment, and a fresh v50 plan-only
  run: pending.

## Teardown

None required; no customer AWS workload was created.

## Observed result

The exact API Gateway reference shape failed on v49 because the model did not
declare the matching computed `id` output. No CodeBuild or Terraform plan ran.
The fix adds only the schema-backed `id/resource_name` output for an
undeclared typed API `api_id` reference and retains provider-schema validation.

## Final boundary

This evidence does not establish a valid Terraform plan, current pricing,
customer approval, deployment, application health, lifecycle behavior, GPU
readiness, or customer certification. The v49 run is terminal and will not be
retried. Any later workload apply requires the exact costed plan to be shown to
the user first.
