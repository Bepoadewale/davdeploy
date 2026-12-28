# test851 — feat(nova): bind the custom-domain decision into the plan request

Date: 2026-12-26

Execution type: real AWS execution, as recorded in the PR's verification report

Customer repository: none (a control-plane change)

Commit: `912fb93038bdd1a3beb232f473006ad59022a2a7` (merge of `feat/custom-domain-plan-binding` into `main`)

AWS account: the control-plane account

AWS region: `us-east-1`

This report was written after the merge from PR #851's verification report; the PR is the primary record.

## Resources created

Recorded in the commands below.

## Commands executed

- `.venv/bin/python -m pytest -q -p no:cacheprovider`: 3105 passed.
- `make lint PY=.venv/bin/python`: exit 0. `pyright`: 0 errors. `make openapi-check`: exit 0.

## Observed result

- None; found by reading `request_generated_plan_run` before the hosted test.

## Teardown

- Plan requests are deduplicated by digest, so after the customer published the DNS validation record, the next plan returned the first run, and the custom domain could never attach. This binds the custom-domain decision (`hostname`, `attach`) into the plan request, for teardown too, compiles exactly that decision, and has the runner admit only a well-formed binding.

## Final boundary

- The hosted custom-domain cycle runs after deploy.
