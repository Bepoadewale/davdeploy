# ticket854: let CloudFront read the custom domain's certificate

PR: https://github.com/Bepoadewale/davdeploy/pull/854
Branch: `fix/cloudfront-get-certificate`

## Problem / goal
The hosted attach apply for `calc.davdeploy.tech` (apply a69c4a50) ended `RECONCILIATION_REQUIRED`. ACM had issued the certificate (RSA-2048, us-east-1), and Terraform's validation wait passed. But every `cloudfront:UpdateDistribution` failed with `InvalidViewerCertificate`: "doesn't exist, isn't in us-east-1 region, isn't valid, or doesn't include a valid certificate chain". CloudFront reads the certificate and its chain as the caller. The apply role's ceiling (`acm:*Tags*`, `De*`, `List*`, `Request*`, `Update*`) and the session allowed no `acm:GetCertificate`.

## Current repo state
`ACM_CERTIFICATE_ACTIONS` and `ACM_CEILING_PATTERNS` omit `acm:GetCertificate`.

## Research / references used
- CloudTrail from 11:50 to 11:52 UTC: only `InvalidViewerCertificate` on UpdateDistribution, and successful DescribeCertificate calls by the apply session.
- AWS re:Post, "CloudFront invalid viewer certificate" and "custom SSL certificate" troubleshooting.

## Work planned for the PR
- Add `acm:GetCertificate` to the tenant-tagged certificate actions (session) and to the ceiling. It is probed on the tagged certificate.
- The role profile is now v23. The v22 template key is retained.

## Acceptance criteria
- The attach apply serves the hostname with the issued certificate.

## Acceptance status
Met locally (the session is 1986 bytes, within the limit). The hosted re-apply follows.

## Tests / validation performed
- A new test in `tests/test_static_site_custom_domain.py`.
- Full suite: 3119 passed. `make lint`, `pyright` and `make openapi-check` are clean.

## Evidence files produced
None.

## Boundaries
GetCertificate returns only the public certificate and its chain, never a private key, and only on certificates tagged for the tenant.

## Follow-up work
Publish the template, update the stack, and re-plan the attach.
