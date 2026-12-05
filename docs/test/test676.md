# test676 — safe Lambda authorization reason diagnostics

Date: 2026-12-05
Execution type: Hosted control-plane plan diagnostics; no customer workload execution
Customer repository: None; no customer repository access or workload execution
Commit: `4d710ead19cecfc18647ee94f05cce2ea837ea79`
AWS account: `654654474502`
AWS region: `us-east-1`

## Resources created

None by this PR. Protected plan `47493926656` uploaded the normal immutable control-plane Lambda package, but no saved Terraform plan was published and no apply ran.

## Commands executed

- The protected plan's safe preflight reported `expected_plan_role` and `access_denied` for all six Lambda `GetFunction` requests.
- Read-only IAM simulation allows `lambda:GetFunction`; no account/root service control policy was found.
- The preflight calls `GetFunction` and `GetFunctionConfiguration` for six fixed control-plane functions. Its output projection contains only code/config KMS metadata and code error category.
- On API failures, stderr is captured in an ephemeral file, classified to fixed labels, and removed by an exit trap. Raw text and identifiers are not printed.
- No local test suites have been run; GitHub-hosted CI passed as recorded below.

## GitHub CI

- PR run `47502187525` passed all eight checks on head `4d710ead19cecfc18647ee94f05cce2ea837ea79`.
- Python lint, type checking, tests, and dependency audit passed.
- Terraform/OpenTofu validation, TFLint, security scan, policy checks, secret scan, documentation conventions, cloud contracts, and local-e2e CI jobs passed.
- No protected plan was run by PR CI; the next protected plan remains pending.

## Observed result

The plan role name is correct, but the Lambda API denies code reads. No KMS metadata or specific denial layer was available in v123. This PR adds safe classification and a separate configuration-only query to narrow the cause.

## Teardown

No teardown was required. No customer workload resources were created.

## Final boundary

No customer approval, decision, workload execution, Terraform apply, or destroy occurred. No IAM permission change is part of this PR.
