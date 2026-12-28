# test821 — feat: static website blueprint, plan policy and CloudFront pricing

Date: 2026-12-26

Execution type: real AWS execution, as recorded in the PR's verification report

Customer repository: none (a control-plane change)

Commit: `ac41791a39132e9841ef8a63f754614c615cfdee` (merge of `feat/static-website-blueprint` into `main`)

AWS account: the control-plane account

AWS region: `us-east-1`

This report was written after the merge from PR #821's verification report; the PR is the primary record.

## Resources created

Recorded in the commands below.

## Commands executed

- `.venv/bin/python -m pytest -q -p no:cacheprovider`: 2914 passed (new `tests/test_static_website_blueprint.py`, 19 tests).
- `make lint` (ratchet: `_grouped_separately` extracted), `pyright` 0 errors, `make openapi-check`: pass.
- Local replay of the hosted plan runner on the compiled blueprint (Terraform 1.14.7, AWS provider 5.100.0, live Price List):
  - `PLAN OK`;
  - findings: `static_site_bucket_reader_review` and `static_site_public_review` (review only);
  - `PRICING COMPLETE 0 898`.

## Observed result

```
FINDING static_site_bucket_reader_review aws_s3_bucket_policy.site_policy ...
FINDING static_site_public_review aws_cloudfront_distribution.site ...
PRICING COMPLETE 0 898 []
```

## Teardown

- a private tenant bucket: ACLs disabled, SSE-S3, emptied at teardown;

## Final boundary

Hosted planning of a static revision needs the plan path, apply scope and plan profile, which come in follow-up PRs.
