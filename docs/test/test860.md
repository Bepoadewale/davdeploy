# test860 — fix(nova): let ACM grant CloudFront use of its managed key

Date: 2026-12-26

Execution type: real AWS execution, as recorded in the PR's verification report

Customer repository: none (a control-plane change)

Commit: `815d6de61a48cbecd311178203ff48fbfb391fb2` (merge of `fix/acm-managed-key-grant` into `main`)

AWS account: the control-plane account

AWS region: `us-east-1`

This report was written after the merge from PR #860's verification report; the PR is the primary record.

## Resources created

Recorded in the commands below.

## Commands executed

- `.venv/bin/python -m pytest -q`: 3129 passed. `make lint` is clean.

## Observed result

- CloudTrail, apply c95dc393: `DescribeKey` OK, then `CreateGrant` AccessDenied ("explicit deny in a session policy", invokedBy acm.amazonaws.com) before each `InvalidViewerCertificate`.

## Teardown

No teardown recorded in the PR.

## Final boundary

- The hosted attach follows the template publish.
