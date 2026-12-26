# ticket823: plan, apply, check and tear down the static website

PR: https://github.com/Bepoadewale/davdeploy/pull/823
Branch: `feat/static-site-apply-scope`

## Problem / goal
A static revision now reaches the plan runner with its verified site (PR #822). Four things are still missing:
- the customer's plan role cannot read CloudFront;
- no apply session may touch CloudFront or write the site's objects;
- nothing proves the site serves the approved page;
- teardown does not know the distribution or its access control.

## Current repo state
- Plan role profile v4 and apply role profile v13 (container).
- The inline apply ceiling is at 10,208 of IAM's 10,240 bytes; the container's ceiling lives in an attached managed policy.

## Research / references used
AWS Service Authorization Reference, CloudFront:
- `CreateDistribution` and `CreateOriginAccessControl` authorize only against `*`; `CreateDistribution` supports `aws:RequestTag`.
- Distribution actions support `aws:ResourceTag`.
- Origin access controls have no condition keys and cannot be tagged.

## Work planned for the PR
- **Plan role profile v5 / plan read v1.9:**
  - adds `cloudfront:GetDistribution`, `GetOriginAccessControl` and `ListTagsForResource`;
  - v4 and v3 roles are still recognised;
  - the session reads only this account's distributions and controls, and only for the blueprint's own distribution;
  - the CloudFront types are blueprint-only, never offered to free-form generation.
- **Apply scope v13** (`_static_site_scope_policy`, 1,319 bytes):
  - `s3:*` on the tenant bucket and its objects;
  - `cloudfront:*` on distributions, with `StringEqualsIfExists` on the tenant tag;
  - origin-access-control actions;
  - `CreateDistribution` only with the tenant request tag;
  - deny outside the bucket and this account's CloudFront, and deny S3 in other accounts.
- **Change checks:** the distribution must carry the tenant tag and a DavDeploy site comment, with no aliases. The access control must be named exactly the tenant prefix. A static site plan never mixes with another blueprint.
- **Apply role profile v14 (ceiling):**
  - the attached managed policy adds the CloudFront actions and `s3:PutObject` on `davdeploy-<account>-*/*`;
  - it denies creating or tagging a distribution without the tenant request tag, and changing, invalidating or deleting one without the resource tag;
  - the inline deny's NotAction folds the 13 `s3:GetBucket*` reads into one pattern and exempts `cloudfront:*` and `s3:PutObject` (9,924 bytes);
  - the template is re-rendered.
- **Preflight:** `static_site_simulation_targets` gives concrete probes, recognised only for the exact recomputed session.
- **Bucket:** `force_destroy` is now false. Teardown already empties the bucket, and the existing rule against forced bucket deletion stays.
- **Health:** after apply, `GET https://<distribution>.cloudfront.net/` must return 200 with a body whose sha256 equals the approved index (retried for up to 10 minutes).
- **Teardown:** distributions (tagged, with a DavDeploy comment) and access controls (tenant name) are recorded by ID and verified absent through CloudFront.
- **Template host:** retains the current discovery (7e0c9f54…) and apply (a4745575…) keys.

## Acceptance criteria
- `SimulateCustomPolicy` with the new ceiling and the static session allows every probe.
- A foreign untagged distribution and another tenant's bucket are explicitly denied.
- The container and Lambda scopes still simulate as allowed.

## Acceptance status
Met (live IAM simulation; unit tests).

## Tests / validation performed
- Live `iam:SimulateCustomPolicy`, account 654654474502:
  - static: 34 probes, 0 denied; foreign untagged distribution: `explicitDeny` ×2; another tenant's bucket: `explicitDeny`;
  - container: 80 probes, 0 denied;
  - Lambda blueprint bucket: 33 S3 actions allowed.
- New `tests/test_static_site_apply.py` (9 tests) plus plan-access tests; full suite 2941 passed.
- Lint, pyright, openapi-check and Terraform validate.

## Evidence files produced
Refreshed `tests/fixtures/static-website` (replayed with `force_destroy = false`).

## Boundaries
After merge, the templates must be published and the connection's plan and apply stacks updated before a hosted run.

## Follow-up work
A hosted deploy, update and teardown of calculator-github-test.
