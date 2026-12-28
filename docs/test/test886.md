# test886 — Log which step refused a Nova apply credential request

Date: 2026-12-27

Execution type: real AWS execution, as recorded in the PR's verification report

Customer repository: none (a control-plane change)

Commit: `366f4ba72d22d75f8039729cbf137ee7dfda174d` (merge of `fix/broker-refusal-stage` into `main`)

AWS account: `381491967415`

AWS region: `us-east-1`

This report was written after the merge from PR #886's verification report; the PR is the primary record.

## Resources created

Recorded in the commands below.

## Commands executed

- `.venv/bin/python -m pytest -q`: 3251 passed.

## Observed result

- API Gateway: `403 POST /api/v1/nova-apply/credentials` for the health request; the Lambda log has no reason.

## Teardown

No teardown recorded in the PR.

## Final boundary

- The hosted log line.
