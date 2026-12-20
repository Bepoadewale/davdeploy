# ticket674 — add Lambda KMS metadata preflight to protected plan

PR: https://github.com/Bepoadewale/davdeploy/pull/674
Branch: `fix/lambda-kms-plan-preflight`

## Problem / goal

Terraform plan failures now identify three control-plane Lambda resources with a denied `lambda:GetFunction`, even though IAM simulation allows the action and CloudTrail has no Lambda denial event. Add a read-only GitHub-hosted preflight that classifies only safe KMS metadata returned by those function reads, without exposing raw code URLs, key ARNs, environment values, or other response contents.

## Current repo state

PR #673 merged at `c0d5a5b1a1f531c6d146d2049c4806bd88641a0d`; its safe failure summary emits fixed Lambda resource addresses. Protected plan `47487060133` reported `aws_explicit_access_denial`, `lambda:GetFunction`, and the labels `aws_lambda_function.policy`, `.cognito_link`, and `.cognito_email_sender`. IAM simulation for the plan role allows `lambda:GetFunction`, while `kms:Decrypt` on the unaliased Cognito custom-email code key returns `implicitDeny`. That key is referenced in the Cognito user pool configuration. This is a plausible cause, not yet verified. No saved plan or apply occurred.

## Research / references used

- Protected plan `47487060133` safe summary.
- Read-only IAM simulation for `lambda:GetFunction` and `kms:Decrypt`.
- Read-only AWS KMS key metadata; key `f08afbab-20b6-4dd4-9efb-842c1c688322` has description `DavDeploy Cognito custom-email sender code encryption`.
- AWS Lambda documentation: `GetFunction` may return a code-source KMS key and a code-level `AccessDeniedException`; the response includes a presigned code URL that must not be logged.
- `infrastructure/terraform/serverless-control-plane/main.tf` function labels and KMS key references.

## Work planned for the PR

- Add a small classifier for the `get-function` response projection, with a fixed function-label allowlist and fixed KMS key categories.
- Add a protected plan workflow step that calls `lambda:GetFunction` only for the six declared control-plane functions, projects only code/config KMS key and error fields, and prints only fixed classifications.
- Suppress API stderr/raw responses and continue planning if the preflight call fails; it must not widen IAM permissions.
- Add regression tests for known and unknown labels/key values and for raw URL/ARN suppression.
- Use GitHub CI only; do not run local test suites for this Nova goal.

## Acceptance criteria

- [x] Preflight queries only the fixed control-plane function labels and only KMS/error metadata.
- [x] Logs contain only fixed labels and classifications; no code URL, key ARN, environment value, customer payload, or raw AWS error.
- [x] Failed preflight remains non-blocking and does not add AWS permissions.
- [x] Tests cover known and unknown function/key values and suppression.
- [ ] PR-head and merged-main GitHub checks pass and exact runs are recorded.
- [ ] One new protected plan yields a more actionable safe KMS diagnosis; no customer action or Terraform apply.

## Acceptance status

The workflow projects only the configured code-source key, function-configuration key, and code error code from six fixed control-plane Lambda names. A classifier maps only fixed function labels, known key IDs, and error categories to safe output. Failed API calls are non-blocking and emit `api_status=unavailable`; no IAM permissions change. Corrected implementation head `1a24ba51ff09688a7fc15a9c67d494aceda864ae` passed all eight GitHub checks in run `47489162066`. Python passed 2,362 tests with one existing Starlette deprecation warning; Ruff passed and `pip-audit` found no known vulnerabilities (private `davdeploy` is not on PyPI). The earlier `TRY004` lint failure and local-e2e verification rerun were corrected. Merged-main CI and the next protected plan remain pending.

## Tests / validation performed

- `git diff --check`: passed after the Ruff correction.
- Local test suites: not run, per owner preference for the active Nova hosted acceptance goal.
- GitHub Actions run `47489162066` passed all eight jobs on head `1a24ba51ff09688a7fc15a9c67d494aceda864ae`. Python ran `make lint && make test && .venv/bin/pip-audit`: Ruff passed; 2,362 tests passed with one Starlette deprecation warning; no known vulnerabilities; private package `davdeploy` could not be audited on PyPI. Cloud contracts and GitHub-hosted integration passed.
- Earlier run `47488527549` failed Ruff `TRY004`; local-e2e demos passed but its final `make verify` caught the same lint failure. The corrected non-object response exception is `TypeError`.

## Evidence files produced

- `docs/tickets/ticket674.md`
- `docs/test/test674.md`
- Private ledger: `/Users/adewale/Projects/DAVDEPLOY_NOVA_GOAL_STATUS.md`

## Boundaries

This change is a read-only diagnostic for DavDeploy's control-plane functions. It does not read customer workloads, request approval, change AWS permissions, or apply/destroy infrastructure.

## Follow-up work

If the preflight confirms a KMS access gap, prepare the narrowest justified control-plane permission change with key-policy and resource-scope evidence. Do not add KMS decrypt permissions or apply infrastructure based on an unverified hypothesis.
