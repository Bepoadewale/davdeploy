# test857 — fix(nova): say a custom domain is attached only when it serves HTTPS

Date: 2026-12-26

Execution type: real AWS execution, as recorded in the PR's verification report

Customer repository: none (a control-plane change)

Commit: `0f9cfef56a1ec877146e1a85742c72e023291da6` (merge of `fix/custom-domain-attached-truthful` into `main`)

AWS account: the control-plane account

AWS region: `us-east-1`

This report was written after the merge from PR #857's verification report; the PR is the primary record.

## Resources created

Recorded in the commands below.

## Commands executed

- `.venv/bin/python -m pytest -q -p no:cacheprovider`: 3125 passed, including the new stage and `serves_https` tests. `make lint`, `pyright` and `make openapi-check` are clean.

## Observed result

- Hosted, after apply a69c4a50 failed: `{"hostname": "calc.davdeploy.tech", "stage": "ATTACHED", "certificate_status": "PENDING_VALIDATION", ...}`.

## Teardown

No teardown recorded in the PR.

## Final boundary

- The hosted check follows the attach re-apply.
