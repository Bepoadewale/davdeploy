# test574 — Bounded Nova reference type mismatch feedback

Date: 2026-11-28
Execution type: Synthetic contract tests and local verification only
Customer repository: `Bepoadewale/davdeploy`
Commit: `00970a24d95fa5ed49ae56d52e62872af8993b52` (tested code commit)
AWS account: not used for this PR validation
AWS region: not used for this PR validation

## Environment

- Repository: `Bepoadewale/davdeploy`
- PR: #574
- Base: `main` at `e437f032c6fb1a18872c7d3089efd213f6ed75ec`
- Execution type: synthetic contract tests and local verification only
- AWS customer workload execution: none

## Resources created

None. No AWS API or customer workload request was made for this PR's tests.

## Commands executed

- `pytest tests/test_terraform_generation.py tests/test_nova_plan_runs.py tests/test_customer_plan_review.py -q`
- `make verify` with the existing Python environment
- `GITHUB_PR_NUMBER=574 python scripts/check_doc_conventions.py`
- `git diff --check`

## Observed result

The focused suites passed 163 tests. Full `make verify` passed 2,121 tests,
Ruff, Actions configuration, OpenAPI, and Compose configuration. Documentation
conventions and diff checks passed. The PR is still a draft and has not been
deployed; the hosted v33 check remains pending.

## Prior hosted evidence

The deployed v32 plan-only run `a7cc20ba-d0ad-40a0-9cfa-ce44eff38207` failed
before Terraform planning with sanitized `reference_type_mismatch` feedback.
No Terraform plan/artifact, customer resources, review decision, apply, destroy,
or certification resulted. The run was not repeated.

## Change and safety checks

Prompt v33 derives feedback categories from the normalized proposal only in
memory. It reports fixed target/consumer resource categories and fixed declared
output/reference type categories. Unknown values map to `other`; identifiers,
output names, paths, and proposal values are not copied. The generator's
existing strict output/type equality check remains in force, and bounded repair
still fails terminally if Nova does not return a valid proposal.

## Validation

- Focused generation, plan-run and review suites: 163 passed.
- Full `make verify`: 2,121 passed; Ruff, Actions configuration, OpenAPI, and
  Compose configuration passed.
- No local Compose stack was started; the fresh-runner integration proof is
  provided by the required GitHub Actions `local-e2e` check.
- Documentation conventions and diff checks passed on the current draft contents.
- CI run `46181246173` passed all seven checks on head `661e8f905f96c2aa4fb6858f3dfca52dabedc765`.
- Automated review completed on that head with no findings.
- A documentation-only update records these results; its fresh merge-gate CI is pending.
- Protected control-plane deployment and one fresh hosted v33 plan-only run:
  pending. Customer approval/apply/destroy/certification are explicitly out of scope.

## Teardown

Not applicable; validation created no containers, volumes, networks, or AWS
resources. Docker inventory contained no images or volumes and only built-in
networks before this check.

## Final boundary

This is synthetic validation evidence, not a successful hosted Nova plan or
customer deployment. No claim is made that a customer workload was applied or
certified.
