# test578 — Bounded unsupported resource type feedback

Date: 2026-11-29
Execution type: Hosted Nova plan-only generation failed before Terraform planning; synthetic tests
Customer repository: `Bepoadewale/davdeploy`
Commit: `093c129a` (implementation and initial evidence commit)
AWS account: `654654474502` (operator/control-plane account also used as isolated customer target)
AWS region: `us-east-1`

## Environment

- PR: #578
- Backend/deployed baseline: `6aff389f08792ca2e02723d92fef3571b48b90cd` (PR #577)
- Control-plane plan `46206239960` and exact saved-plan apply `46206687017` succeeded.
- API `/healthz` returned HTTP 200; six control-plane Lambda package hashes
  matched.
- AWS caller identity was read-only verified as account `654654474502`; the
  Terraform monitor had 75 records and zero active operations.
- Hosted run `8a3cd6c2-d929-42c4-9574-89e8cd664f49` is terminal `FAILED`, prompt
  v36, two attempts/one repair, 15,924 input tokens, 6,452 output tokens,
  32,208 ms. Its only safe issue is `unsupported_resource_type`. It produced no
  CodeBuild plan or artifact. The submitted source revision remains
  unapproved/`UNEXECUTED_APPROVAL_ONLY`.

## Resources created

No customer AWS resources, Terraform plans, saved plans, CodeBuild jobs, or
workload artifacts were created by the hosted run. No teardown is required.
Control-plane resources and state were not changed by this PR's implementation
or tests.

## Commands executed

- `PYTHONPATH=apps/api/src /Users/adewale/Projects/davdeploy/.venv-pr399/bin/python -m pytest tests/test_nova_plan_access.py tests/test_terraform_generation.py tests/test_customer_plan_review.py tests/test_nova_plan_runs.py -q` — 203 passed.
- `GITHUB_PR_NUMBER=578 make verify PYTHON=/Users/adewale/Projects/davdeploy/.venv-pr399/bin/python VENV=/Users/adewale/Projects/davdeploy/.venv-pr399` — 2,130 tests passed; Ruff, Actions configuration, OpenAPI, and Compose syntax passed. The final documentation convention check initially identified the section heading below; it was corrected and is being rerun separately.
- `GITHUB_PR_NUMBER=578 python3 scripts/check_doc_conventions.py` and `git diff --check` — passed after correcting the required section headings.
- PR CI run `46208305601` passed all seven checks on implementation head
  `1666e69dd8b6f0a87cdb54d0b191c40b06eaa408`, including GitHub-hosted
  `local-e2e`. Automated review completed on that head with no findings.
- Final evidence-head CI run `46208772695` passed all seven checks on
  `15b568cec9746e2998c90e23efde54f48308695d`, including GitHub-hosted
  `local-e2e`.

## Observed result

The v36 validator feedback did not identify which proposed AWS resource type
was outside the fixed plan-access profile. This PR adds an allowlisted list of
at most eight type labels to Nova repair feedback and persisted diagnostics;
it does not expose resource IDs, names, arguments, paths, or values. The
resource allowlist, plan permissions, and execution gates remain unchanged.

## Teardown

Not applicable. The hosted run failed before Terraform planning and created no
customer workload resources.

## Final boundary

This record is not a successful hosted Terraform plan, customer approval,
application deployment, health verification, recovery, destroy, or
certification. No customer workload has been applied or certified.
