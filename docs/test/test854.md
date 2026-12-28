# test854 — fix(nova): let CloudFront read the custom domain's certificate

Date: 2026-12-26

Execution type: real AWS execution, as recorded in the PR's verification report

Customer repository: none (a control-plane change)

Commit: `c91fa9eb133e7d60d729228234d0f2e6a8a098ee` (merge of `fix/cloudfront-get-certificate` into `main`)

AWS account: the control-plane account

AWS region: `us-east-1`

This report was written after the merge from PR #854's verification report; the PR is the primary record.

## Resources created

Recorded in the commands below.

## Commands executed

- `.venv/bin/python -m pytest -q -p no:cacheprovider`: all passed, including the new test. `make lint`, `pyright` and `make openapi-check` are clean.
- Attach-phase session size: 1986 bytes.

## Observed result

- CloudTrail: `UpdateDistribution InvalidViewerCertificate The specified SSL certificate doesn't exist, isn't in us-east-1 region, isn't valid, or doesn't include a valid certificate chain.` The certificate is `ISSUED`, `RSA-2048`.

## Teardown

No teardown recorded in the PR.

## Final boundary

- The hosted re-apply follows the template publish and stack update.
