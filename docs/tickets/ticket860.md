# ticket860: Let ACM grant CloudFront use of its managed key

PR: #860
Branch: fix/acm-managed-key-grant

## Problem / goal

After #858 the custom-domain attach still failed with CloudFront
`InvalidViewerCertificate`. ACM's `kms:DescribeKey` on `alias/aws/acm` now
succeeded, but its next call, `kms:CreateGrant` on the same key (which gives
CloudFront use of the certificate's private key), was denied by the session's
`NotResource` deny.

## Current repo state

The role ceiling allows ACM only `kms:DescribeKey` on its managed key, and the
domain session exempts only that action from its deny.

## Research / references used

- CloudTrail for apply c95dc393: `DescribeKey` succeeded; `CreateGrant` was
  denied ("explicit deny in a session policy", `invokedBy: acm.amazonaws.com`)
  next to each failed `UpdateDistribution`.

## Work planned for the PR

- Role ceiling: the ACM key statement allows `kms:CreateGrant` and
  `kms:DescribeKey`, only via `acm.*.amazonaws.com` on `alias/aws/acm`. It
  stays one statement because the inline ceiling is at IAM's 10,240-byte limit.
- Domain session: the read statement includes `kms:CreateGrant`, and the deny
  exempts `kms:*`. The session allows only these two KMS actions, and stays at
  2030 of 2048 bytes.
- Preflight probes the grant through ACM. Role profile v25, scope v18, template
  re-rendered, published v24 key retained.

## Acceptance criteria

- ACM can grant CloudFront use of its own managed key during an attach; no
  other KMS access is added.

## Acceptance status

Met locally; hosted re-attach follows the template publish.

## Tests / validation performed

- `pytest` (3129 passed), with the regression test extended to the grant.
- `make lint`.

## Evidence files produced

The re-rendered `infrastructure/cloudformation/customer-nova-apply-role.yaml`.

## Boundaries

- Only ACM, only its managed key.

## Follow-up work

- Publish the template, replan the attach and verify HTTPS on the hostname.
