# test889 — Report an attached custom domain's certificate as issued

Date: 2026-12-27

Execution type: real AWS execution, as recorded in the PR's verification report

Customer repository: none (a control-plane change)

Commit: `a81f76de3370a2a21e1b13c47c7bce47af52c04f` (merge of `fix/attached-certificate-status` into `main`)

AWS account: the control-plane account

AWS region: `us-east-1`

This report was written after the merge from PR #889's verification report; the PR is the primary record.

## Resources created

Recorded in the commands below.

## Commands executed

- `curl https://calc.davdeploy.tech/`: 200, TLS verify 0.

## Observed result

- `domain after attach {"stage": "ATTACHED", "certificate_status": "PENDING_VALIDATION", …}` then `https 200 6646 bytes tls TLSv1.3 cert names ['calc.davdeploy.tech'] issuer Amazon`.

## Teardown

No teardown recorded in the PR.

## Final boundary

- None beyond the hosted display.
