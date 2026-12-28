# test858 — fix(nova): let ACM read its managed key when CloudFront checks a certificate

Date: 2026-12-26

Execution type: real AWS execution, as recorded in the PR's verification report

Customer repository: none (a control-plane change)

Commit: `db67516b257ca1172b0e35ec1ae63871e3217c5f` (merge of `fix/acm-managed-key` into `main`)

AWS account: the control-plane account

AWS region: `us-east-1`

This report was written after the merge from PR #858's verification report; the PR is the primary record.

## Resources created

Recorded in the commands below.

## Commands executed

- `.venv/bin/python -m pytest -q`: 3126 passed, including the new regression test. `make lint`, `make openapi-check` and `scripts/check_doc_conventions.py` are clean.

## Observed result

- CloudTrail, apply session 15b74560: `kms:DescribeKey` on the `alias/aws/acm` key, `invokedBy: acm.amazonaws.com`, AccessDenied "with an explicit deny in a session policy". It appears alongside every `UpdateDistribution` that failed with `InvalidViewerCertificate`.

## Teardown

No teardown recorded in the PR.

## Final boundary

- The hosted attach follows the template publish and replan.
