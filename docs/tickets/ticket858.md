# ticket858: Let ACM read its managed key when CloudFront checks a certificate

PR: #858
Branch: fix/acm-managed-key

## Problem / goal

Attaching a custom domain to a static website failed on every apply with
CloudFront `InvalidViewerCertificate` ("The specified SSL certificate doesn't
exist, isn't in us-east-1 region, isn't valid, or doesn't include a valid
certificate chain"). The certificate was issued and valid; the same request made
by an administrator succeeded.

CloudTrail for the apply session showed the cause: while checking the
certificate, CloudFront has ACM act as the caller, and ACM calls
`kms:DescribeKey` on `alias/aws/acm` (the AWS managed key that protects the
certificate's private key). The static-site session's `NotResource` deny
covered every KMS key, so that call failed with an explicit session-policy deny
and CloudFront reported the certificate as invalid.

## Current repo state

- The static-site domain session allows ACM actions only on tenant-tagged
  certificates and denies everything outside the bucket, CloudFront and
  certificates.
- The role ceiling bounds KMS to the DynamoDB, Lambda and RDS managed-key calls.

## Research / references used

- CloudTrail `DescribeKey` events from the failed apply session
  (`invokedBy: acm.amazonaws.com`, "explicit deny in a session policy").
- AWS docs: forward access sessions, `kms:ViaService`, `kms:ResourceAliases`.

## Work planned for the PR

- Role ceiling: allow `kms:DescribeKey` only with `kms:ViaService`
  `acm.*.amazonaws.com` on keys aliased `alias/aws/acm`.
- Domain session: add `kms:DescribeKey` to the read-only statement and exempt it
  from the `NotResource` deny. This keeps the session under the 2048-byte STS
  limit, and the ceiling narrows the read to ACM's own key.
- The preflight probes simulate that read through ACM.
- Role profile v24, apply scope v17; re-render the customer template; retain
  the published v23 template key.

## Acceptance criteria

- The attach session lets ACM describe its managed key; the ceiling allows no
  other new KMS access.
- The session stays within the STS size limit.
- Full test suite, lint, OpenAPI and doc checks pass.

## Acceptance status

Met locally; hosted re-attach follows the template publish.

## Tests / validation performed

- `pytest` (3126 passed), including a new regression test for this failure.
- `make lint`, `make openapi-check`, `scripts/check_doc_conventions.py`.

## Evidence files produced

None beyond the re-rendered `infrastructure/cloudformation/customer-nova-apply-role.yaml`.

## Boundaries

- `kms:DescribeKey` is a metadata read; no encrypt, decrypt or grant is added.
- No change to which certificates the session can reach.

## Follow-up work

- Publish the v24 template, update the test stack, replan and re-run the attach.
