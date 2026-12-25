# ticket811: build container images in an isolated, credential-free CodeBuild project

PR: https://github.com/Bepoadewale/davdeploy/pull/811
Branch: `feat/container-image-packaging`

## Problem / goal
The container web service blueprint (PR #807) needs the customer's image, built
from their repository's Dockerfile, without the operator doing anything. A
Docker build runs untrusted customer code and needs a privileged CodeBuild
environment. It must not run where any DavDeploy or customer credential is
reachable.

## Current repo state
- "Package source" (`build-artifact`) builds a Lambda ZIP in the customer
  executor project, which holds broad execution permissions.
- The legacy App Runner image build pushes with customer credentials.
- `container_image_archive.py` verifies OCI archives.

## Research / references used
- The live ECS Express spike: `docker buildx build --output type=oci`
  produced a verifiable single-platform archive.
- ECR Public `vend/moby/buildkit:buildx-stable-1`, which avoids Docker Hub
  limits for the BuildKit builder image.

## Work planned for the PR
- **New `davdeploy-container-image-build` CodeBuild project.** It is
  privileged, and its role can only write its own logs. It clones the public
  repository at the verified commit, builds `Dockerfile` for linux/amd64 into
  an OCI archive, and uploads it through one presigned PUT URL for the run's own
  `image.tar` key.
- **Packaging route.** A container revision (`aws-app-runner`/`aws-ecs-fargate`)
  packages through the same "Package source" API. The run is marked
  `DAVDEPLOY_ARTIFACT_KIND=container-image`, and the executor dispatches it to
  the builder with only the source and the URL.
- **Completion.** Nothing the builder reports is trusted. The worker lists the
  key (exactly one version), streams it through `verify_image_archive`, and
  writes the result itself: archive sha256, version, manifest digest, port
  (the image's one EXPOSEd TCP port) and health path (label
  `tech.davdeploy.health-path`, default `/healthz`).
- **API role.** StartBuild/BatchGetBuilds on the builder, and Get/Put on
  `.../artifacts/*/*/image.tar` only. The completion rule also matches the
  builder project.

## Acceptance criteria
- A container revision's packaging run targets `image.tar` and the builder.
  It cannot run Lambda phases.
- The builder gets no role ARN or other credential-bearing input.
- An ambiguous, replaced, tampered or empty upload never becomes ARTIFACT_READY.

## Acceptance status
Met in tests; the live build follows the deploy.

## Tests / validation performed
- Full suite, lint, pyright, openapi-check, terraform-validate.
- New `tests/test_nova_container_image_build.py`, a container packaging
  service test, and port and health-path archive tests.
- The real fitness-backend image verifies at port 8000, `/healthz`.

## Evidence files produced
None.

## Boundaries
- Public GitHub repositories only.
- Archives are capped at 400 MiB.
- Planning with the image comes next.

## Follow-up work
- Nova plan selection and staging of the verified image.
- Apply-time push verification.
- Teardown and health checks.
- Hosted certification.
