# ticket908: deploy every blueprint to eu-west-1 as well as us-east-1

PR: #908
Branch: regions-eu-west-1

## Problem / goal
Every blueprint refused regions other than us-east-1. The web form already offers eu-west-1. The goal is to support a second region with the right regional facts, then certify each blueprint there.

## Current repo state
- Guards in the container, VM, EKS, PostgreSQL and static-site blueprints. The serverless blueprint had none.
- The VM and EKS blueprints knew only us-east-1's CloudFront origin-facing prefix list.
- Price List lookups filtered on us-east-1 usage-type names. Aurora Data API and Valkey pricing refused other regions.
- PostgreSQL subnets hardcoded `us-east-1a` and `us-east-1b`.
- A static site's certificate would have been requested in the plan's region, but CloudFront accepts only us-east-1 certificates.
- The fallback intent parser recognised only us-east-1.

## Research / references used
- `aws ec2 describe-managed-prefix-lists` for `com.amazonaws.global.cloudfront.origin-facing`: us-east-1 `pl-3b927c52`, eu-west-1 `pl-4fa04526`.
- `aws pricing get-products` in eu-west-1: usage types carry `EU-`, for example `EU-RDS:GP3-Storage`, `EU-CW:AlarmMonitorUsage`, `EU-RDS:Data-API-Usage` and `EU-CachedData:Valkey`. Some us-east-1 names carry `USE1-`.
- The SSM AMI parameters resolve in eu-west-1. The deploy, plan and discovery role templates name no region.

## Work planned for the PR
- New `regions.py`: `SUPPORTED_REGIONS`, the prefix lists, `require_supported` and `regional_usage_type`.
- Each blueprint guard uses it. PostgreSQL zones follow the region.
- `_regional_rate` maps usage-type filters to the region. The Data API and Valkey refusals are gone.
- Outside us-east-1, the trusted Terraform configuration adds an aliased us-east-1 provider and uses it only for ACM certificates. The static site's session policy names us-east-1 certificates whatever the plan's region.
- The fallback parser detects either region.
- README region note.

## Acceptance criteria
- Each blueprint compiles in eu-west-1 with that region's zones, registry and prefix list. Pricing asks for the region's usage types. Certificates stay in us-east-1.
- An unsupported region is refused with the supported list.

## Acceptance status
Met in unit tests. Live eu-west-1 certification follows the deploy.

## Tests / validation performed
- `.venv/bin/python -m pytest -q tests -p no:cacheprovider`: 3359 passed.
- `make lint`: passed.

## Evidence files produced
- `tests/test_regions.py` (9 tests).

## Boundaries
- No deploy-role change: its permissions name no region.
- Other regions need a row in each table in `regions.py`, then certification.

## Follow-up work
- Certify each blueprint in eu-west-1 and record it in docs/test.
