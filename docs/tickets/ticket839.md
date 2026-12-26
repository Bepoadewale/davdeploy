# ticket839: Redis-compatible cache add-on for the container blueprints

PR: https://github.com/Bepoadewale/davdeploy/pull/839
Branch: `feat/container-cache-addon`

## Problem / goal
Workload type 3 of the build list: add Redis to the container web service, container + PostgreSQL and container + worker blueprints. An app that uses Redis, Valkey or a cache (in its prompt or its repository's dependencies) gets a private, TLS-only ElastiCache Serverless for Valkey cache. The app gets the cache's address with no manual setup.

## Current repo state
- The container blueprints had no cache. Redis in a repository mapped to `nosql_data`, which containers do not offer.

## Research / references used
- AWS provider 6.75.0 `aws_elasticache_serverless_cache` and `aws_ssm_parameter`, from local `terraform plan` runs (Terraform 1.14.7) of all three variants.
- AWS managed policy `AmazonElastiCacheFullAccess`: ElastiCache creates the cache's VPC endpoints with the caller's credentials (`ec2:CreateVpcEndpoint` limited to `com.amazonaws.elasticache.serverless.*`, tagged `AmazonElastiCacheManaged=true`).
- AWS Price List `AmazonElastiCache`, product family `ElastiCache Serverless`, engine Valkey: `CachedData` (GB-hours) and `ElastiCacheProcessingUnits` (ECPUs).

## Work planned for the PR
- **Blueprint:**
  - with the `cache` capability, every container blueprint adds two private cache subnets, a group allowing TCP 6379–6380 from the tenant VPC only, and a Valkey 8 serverless cache;
  - the cache has no snapshots, and usage limits of 1 GB data and 1,000 ECPUs per second;
  - the web service gets `REDIS_HOST`, `REDIS_PORT` and `REDIS_TLS`;
  - the worker reads `REDIS_HOST` from a tenant-named String parameter at task start, because a JSON task definition cannot reference the endpoint.
- **Intent and catalogue:** a `cache` capability (`aws-cache` module); redis, valkey and memcached in a repository now map to it.
- **Policy:**
  - the container check proves the cache's shape, network and endpoint bindings, and the parameter's value reference;
  - the general Redis-ingress and SecureString checks defer to it for these two resources only.
- **Pricing:**
  - storage and ECPU lines bounded by the cache's own limits;
  - Standard-tier parameters are priced at zero.
- **Apply access (scope v15):**
  - `elasticache:*` on the tenant's cache;
  - with a worker, `ssm:*` on the tenant's parameter, folded into one tenant-named pattern to fit the STS limit;
  - simulation probes for each.
- **Ceiling (role profile v18):**
  - the serverless cache actions;
  - endpoint creation only for ElastiCache's service, only in tagged subnets, groups and VPCs, tagged and deleted only as ElastiCache-managed;
  - the ElastiCache service-linked role;
  - the tenant parameters;
  - the task execution role may read `davdeploy-*-cache-host` parameters.
- **Plan reads (read scope v1.11, plan role profile v7):** cache and parameter reads. v3–v6 roles still verify.
- **Teardown:** records the cache and the parameter, and verifies they are gone.

## Acceptance criteria
- All three real plans pass the container policy with reviews only, price completely, and get apply scope v15 within the STS size limit.
- A cache without usage limits, open to outside the tenant network, or a parameter holding anything but the endpoint, is denied.
- A cache outside the tenant is refused for apply and teardown.

## Acceptance status
Met in tests and the local replays. The hosted cycle follows the template publish.

## Tests / validation performed
- `pytest -q`: 3053 passed, including the 24 tests in `tests/test_container_cache_blueprint.py`.
- `make lint`, `pyright`, `openapi-check` and `terraform-validate`: passed.
- Local replays (web / PostgreSQL / worker): pricing COMPLETE at 4230–13426, 4270–31272 and 5496–16124; apply `nova-apply-plan-scope.v15`; apply sessions of 1619, 1758 and 1920 bytes.

## Evidence files produced
`tests/fixtures/container-cache/{web,postgres,worker}-{plan,proposal}.json`.

## Boundaries
- The cache is Valkey serverless only, with fixed 1 GB and 1,000 ECPU/s limits. There is no Memcached and no node-based cluster.
- Apps connect over TLS without authentication; the cache is reachable only from the tenant VPC.

## Follow-up work
- Publish both templates and update the apply and plan stacks.
- Run the hosted cycle with a Redis-using fitness-backend image.
