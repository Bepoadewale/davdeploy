# test852 — fix(nova): probe certificate requests the way IAM evaluates them

Date: 2026-12-26

Execution type: real AWS execution, as recorded in the PR's verification report

Customer repository: none (a control-plane change)

Commit: `6424a12373fce64b561d61056791ac53365d9f78` (merge of `fix/custom-domain-probes` into `main`)

AWS account: the control-plane account

AWS region: `us-east-1`

This report was written after the merge from PR #852's verification report; the PR is the primary record.

## Resources created

Recorded in the commands below.

## Commands executed

- `_simulate_plan_permissions` against the live v21 role: request phase 44 pairs verified, attach phase 44 verified. Before this change, the response was invalid.
- `.venv/bin/python -m pytest -q -p no:cacheprovider`: 3107 passed. `make lint`: exit 0. `pyright`: 0 errors.

## Observed result

- Hosted preflight: `"status": "UNVERIFIABLE", "detail": "IAM permission simulation response is invalid"`.
- Simulator: `acm:RequestCertificate` on `*` → `allowed`, `EvalResourceName` `arn:${Partition}:acm:$region:${Account}:certificate/*`; on a concrete ARN → `implicitDeny`.

## Teardown

No teardown recorded in the PR.

## Final boundary

- The hosted re-run follows the deploy.
