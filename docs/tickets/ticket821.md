# ticket821: static website blueprint, plan policy and CloudFront pricing

PR: https://github.com/Bepoadewale/davdeploy/pull/821
Branch: `feat/static-website-blueprint`

## Problem / goal
A packaged static site (PR #819) must compile into a reviewable plan. That
needs three things:
- one fixed, safe AWS shape;
- a policy that admits exactly that shape;
- a complete, conservative price for it.

## Current repo state
- No blueprint for static websites.
- The generic CloudFront origin check denied an S3 origin signed by an origin
  access control.
- Ownership had no rule for the untaggable `aws_cloudfront_origin_access_control`.
- Pricing had no CloudFront mapping.

## Research / references used
- **Local replay** of the hosted plan runner (Terraform 1.14.7, AWS provider
  5.100.0) on the compiled blueprint. The output is committed as
  `tests/fixtures/static-website`.
- **AWS Price List `AmazonCloudFront`:** first-tier transfer is 0.085 USD/GB
  for the US, Canada and Europe, and 0.110 USD/GB for the Middle East.
  HTTPS requests are 0.010–0.012 USD per 10k.

## Work planned for the PR
**Blueprint** `static-website-v1` (`nova_static_site_blueprint.py`):
- **Bucket:** the tenant bucket `davdeploy-<account>-<suffix>`. It is private,
  with ACLs disabled, SSE-S3, `force_destroy` because DavDeploy owns its
  contents, and no object lock.
- **Bucket policy:** CloudFront in the customer's own account may read and
  list; cleartext is denied.
- **Origin access control:** one, signing with SigV4.
- **Distribution:** one, on PriceClass_100 with HTTP/2 and HTTP/3 over HTTPS
  (redirect), using AWS's managed CachingOptimized and SecurityHeaders
  policies. It has no aliases, logging, WAF or edge code. Missing pages go to
  `/404.html` if the site has one, otherwise to `/index.html` (SPA routing).
- **Site identity:** the distribution's comment names the approved site digest.

**Publish step:** the plan runner adds the trusted
`terraform_data.static_site_publish`. It runs
`python3.12 -m davdeploy.static_site_archive` with the approved digest after
the bucket, policy and distribution exist. A new digest replaces it.

**Plan policy** (`generated_plan_static_site_policy.py`):
- checks the exact inventory and every value;
- requires the publish step to be the runner's own;
- adds review findings for the public site and the account-wide CloudFront reader.

The generic origin check accepts an origin with neither S3 nor custom config
only when it is the plan's bucket signed by the plan's control.

**Ownership:** the access control is owned only when exactly one of the
plan's distributions uses it.

**Pricing:**
- CloudFront transfer and HTTPS requests are priced at the highest first-tier
  rate of any price class 100 location, with no free allowance.
- Default bounds: 0–50 GB and 0–2M requests a month.
- Static revisions get default S3 bounds when unsized: 1 GB stored, 50k
  writes, 2M reads, no S3 egress.
- The access control is zero-charge.

## Acceptance criteria
- The replayed plan has only review findings.
- Pricing is COMPLETE (0–8.98 USD) and approval-eligible.
- Any change to the shape is denied, and leaves CloudFront unpriced outside
  the blueprint.

## Acceptance status
Met: local replay and tests.

## Tests / validation performed
- `tests/test_static_website_blueprint.py` (19 tests).
- Full suite: 2914 passed.
- Lint, pyright, openapi-check.
- Local replay: `PRICING COMPLETE 0 898`; findings are `static_site_bucket_reader_review` and `static_site_public_review`.

## Evidence files produced
`tests/fixtures/static-website/{plan,proposal,main.tf}.json`.

## Boundaries
Not yet wired into hosted planning:
- the service plan path and manifest (`static_site` evidence);
- the apply scope and role ceiling;
- the plan role profile;
- the archive restore, health probe and teardown.

## Follow-up work
The static site plan and apply path, apply scope v14, plan profile v5, then a hosted certification.
