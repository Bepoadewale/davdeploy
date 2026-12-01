# test618 — Nova proposal-envelope reconciliation

Date: 2026-12-01

Execution type: Hosted Nova plan-only validation plus source implementation; no customer infrastructure execution.

Customer repository: Synthetic Nova validation scenario; source contents were not retrieved.

Commit: `4800da860250f2f2f21b609899c9ed022068cce6` (deployed source for the observed run)

AWS account: `654654474502`

AWS region: `us-east-1`

## Resources created

No AWS customer workload resources were created. The hosted run failed during proposal validation before CodeBuild or Terraform. No customer plan was approved, applied, or destroyed.

## Commands executed

- Confirmed hosted run `e3a45c2d-1078-4dad-b629-38641fc29e77` is terminal `FAILED` with no artifact.
- Queried only the run's safe status and allowlisted generation diagnostics through the authenticated CLI session; no raw model output, plan, state, or token was retrieved.
- Observed prompt `terraform-nova2-contract-v72`, 2 attempts, 1 repair, 24,272 input tokens, 5,276 output tokens, 25,956 ms, and unavailable estimated cost.
- Sanitized feedback contains one `extra_forbidden` finding at `proposal`. No secret-reference finding was reported.
- No customer approval, apply, or destroy occurred.
- `PYTHONPATH=apps/api/src /Users/adewale/Projects/davdeploy/.venv/bin/python -m pytest -q tests/test_terraform_generation.py tests/test_customer_plan_review.py tests/test_nova_plan_runs.py` — 208 passed.
- `make verify PY=/Users/adewale/Projects/davdeploy/.venv/bin/python VENV=/Users/adewale/Projects/davdeploy/.venv` — 2,235 passed; Ruff, Actions configuration, OpenAPI snapshot, and Compose syntax passed.
- `GITHUB_PR_NUMBER=618 python3 scripts/check_doc_conventions.py` and `git diff --check` — passed.
- Bootstrap CI run `46601541356` failed only `docs-conventions` because the initial placeholder ticket lacked required sections; the documentation was completed before implementation.
- Implementation-head CI run `46601879999` and evidence-head CI run `46602590118` each passed all seven jobs. This final note update is docs-only and still needs final-head CI.

## Observed result

The hosted v72 run failed terminally before CodeBuild. The saved-plan gate remains unmet. Offline regression coverage accepts only exact duplicated envelope fields and rejects mismatched, extra, or excessive envelope shapes. Full local validation passes.

## Teardown

No workload resources were created, so no teardown is required.

## Final boundary

The submitted same-content review revision remains unapproved and unexecuted. No valid costed, policy-checked saved plan or customer workload is claimed.
