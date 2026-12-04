# ticket656 — normalize Lambda execution-role ARN references

PR: https://github.com/Bepoadewale/davdeploy/pull/656
Branch: `fix/nova-v104-iam-role-arn-656`

## Problem / goal

The single hosted v103 request failed with a typed reference to an unknown output on an `aws_iam_role` used by `aws_lambda_function.role`. The existing guidance described the provider-computed role ARN, but Nova still returned a bad output name. Add a narrow deterministic normalization before strict contract validation, and retain a fresh hosted plan-only request as the acceptance check.

## Work planned

- [x] Repair only a complete `resource_reference` with `value_type=aws_arn` from an existing Lambda `role` argument to an exact `aws_iam_role` target.
- [x] Add the provider-computed `arn` output only when absent and rewrite only that reference to `arn`.
- [x] Fail closed for malformed or ambiguous IDs, wrong consumer/target/field/type, or invalid/sensitive/duplicated ARN output declarations.
- [x] Advance the prompt contract to v104 and add regression cases including source immutability.
- [ ] Required PR and merged-main CI pass.
- [ ] Protected release, fresh read-only preflight, and exactly one v104 hosted plan-only request complete.

## Evidence and validation

- Prior hosted v103 failure and release evidence: `docs/test/test654.md`.
- Local test suites are not run under the active owner preference. `git diff --check` is whitespace validation only.
- CI commands, outcomes, relevant logs, and unverified behavior will be recorded in the PR verification report.

## Safety boundary

Never replay the terminal v103 run. Do not approve, apply, or destroy customer workload infrastructure. Never inspect or persist raw model output, customer payloads, credentials, signed URLs, saved plans, or Terraform state. Stop at a valid review-only plan.
