# test672

Date: 2026-12-05
Execution type: Hosted control-plane planning diagnostic; no customer workload execution
Customer repository: `Bepoadewale/fitness-backend` (context only; no customer workload access or execution)
Candidate: Lambda read-action diagnostic allowlist
Commit: validated PR head `87a1ab6a3a9f5c8e0705315129deb6fa1b241d68`; this file records its CI result
AWS account: `654654474502`
AWS region: `us-east-1`

## Resources created

Protected plan `47481480065` uploaded the normal versioned control-plane Lambda package before planning failed. It did not publish a Terraform saved plan. No customer workload resources or applied infrastructure were created.

## Commands executed

- `gh run view --job 145553244073 --log | rg "Terraform plan failed; diagnostic_categories="` returned `aws_explicit_access_denial; terraform_resource_types=aws_lambda_function` and no action.
- Read-only CloudTrail lookup around `2026-12-05T05:00:20Z`–`05:01:30Z` showed expected absent S3 settings and no failed authorization event.
- `aws iam simulate-principal-policy` for the plan role allowed five common Lambda read actions with no missing context.
- Added only those five fixed Lambda action labels to the safe summary allowlist and added regression cases for recognized and unknown operation names.
- PR-head CI `47482246597` passed all eight jobs: `terraform-security`, `python`, `cloud-contracts`, `secrets`, `supply-chain`, `docs-conventions`, `local-e2e`, and `policy`. Python ran `make lint && make test && .venv/bin/pip-audit` with 2,355 passed and one Starlette deprecation warning; `pip-audit` found no known vulnerabilities but could not audit private `davdeploy` because it is not on PyPI. Cloud contracts ran `make terraform-validate && make kubernetes-render`; GitHub-hosted integration completed.
- `git diff --check` and `git diff --cached --check` passed. No local test suites were run.

## Observed result

The protected v119 plan failed during Terraform planning. The resource type is known, but Lambda actions were not in the safe allowlist. No raw Terraform diagnostic was retrieved or printed, and the terminal run will not be replayed.

## Teardown

No teardown was required. No customer workload resources were created.

## Final boundary

No apply, customer decision, approval, customer workload execution, or destroy has occurred. A new protected plan runs only after CI and merge; apply remains gated on successful reviewed plan scope.
