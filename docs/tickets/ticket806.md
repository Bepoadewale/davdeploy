# ticket806: per-blueprint AWS provider pins and a verified OCI image pusher

PR: https://github.com/Bepoadewale/davdeploy/pull/806
Branch: `feat/provider-pins-and-image-archive`

## Problem / goal

This is the first step toward the container workload type, which uses ECS Express. Two prerequisites:

1. **The provider.** Hosted plan and apply pin one AWS provider, 5.100.0. `aws_ecs_express_gateway_service` exists only in provider 6.x. Moving every blueprint to 6.x would put both certified serverless blueprints back into certification.
2. **The image.** A customer's service must run from an image in the customer's own ECR, so it keeps working without DavDeploy. The runner has no container daemon.

## Current repo state

`main` at `b2005ee` (PR #805).

## Research / references used

- A live spike in account 654654474502 using provider 6.75.0. It created an ECR repository, ran an API-only image push from a local-exec step, then created the ECS Express service. The 60 MB image was pushed through the ECR layer APIs with its manifest digest unchanged.
- ECR `InitiateLayerUpload`, `UploadLayerPart`, `CompleteLayerUpload` and `PutImage` API references.

## Work planned for the PR

- `terraform_provider_pins`: two pins, 5.100.0 and 6.75.0, each with its checked-in lockfile.
  - A proposal gets 6.x only when it declares a 6.x-only type (`aws_ecs_express_gateway_service`). The certified blueprints keep 5.100.0.
  - The plan runner writes that pin's constraint and lockfile.
  - The result check requires the proposal's own pin.
  - Apply accepts only a version and lockfile digest pair from the table.
- `container_image_archive`:
  - `verify_image_archive` streams an untrusted OCI archive once. It checks every entry, every blob digest and size, one linux/amd64 OCI manifest, its config, and the layer media types and limits.
  - `push_image_archive` uploads the verified blobs and the unchanged manifest bytes to one ECR repository. Parts are retried, and the push refuses any other digest.

## Acceptance criteria

- [x] Certified blueprints still plan and apply with 5.100.0, and the suite is unchanged.
- [x] An ECS Express proposal selects 6.75.0.
- [x] Apply refuses a version paired with another pin's lockfile, or an unknown version.
- [x] Tampered, foreign-platform, multi-manifest, unexpected-entry and oversized archives are refused.
- [x] A push keeps the approved digest and skips blobs already present.

## Acceptance status

Met locally. The container blueprint that uses these pieces follows in later PRs.

## Tests / validation performed

`pytest`: 2,793 passed. `make lint`, `pyright` and `terraform-validate` pass.

## Evidence files produced

None.

## Boundaries

No blueprint offers ECS Express yet, so hosted behaviour is unchanged.

## Follow-up work

- The container blueprint, with its policy, pricing and access.
- An isolated image build.
- Health checks.
- Hosted certification.
