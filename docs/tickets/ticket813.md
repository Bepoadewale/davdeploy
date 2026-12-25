# ticket813: plan and apply container revisions with their verified image

PR: https://github.com/Bepoadewale/davdeploy/pull/813
Branch: `feat/container-nova-plan`

## Problem / goal
A container revision can now be packaged into a verified image (PR #811, live).
The Nova plan path still accepted only Lambda ZIPs, so the container web service
blueprint (PR #807) could not be planned or applied from the product.

## Current repo state
- Nova plans resolve the latest `ARTIFACT_READY` packaging run, stage the
  Lambda bytes for the plan build, and record `source_artifact` (manifest v23).
- The blueprint's trusted push step expects `customer-image.tar` in the apply
  workspace.

## Research / references used
- Live packaging run 38876cdb (fitness-backend a777df3): `ARTIFACT_READY`,
  60,198,400-byte archive, manifest `sha256:012de195…`, port 8000, `/healthz`.
  The builder took 20 seconds.

## Work planned for the PR
- **Receipts.** `nova_source_artifact` accepts image receipts: key `image.tar`,
  plus a `container_image` {manifest_digest, container_port, health_path} with
  exactly those fields. Lambda readers refuse image receipts.
- **Plan.**
  - Planning resolves a container revision's image build. It confirms the exact
    version still exists (HEAD) instead of reading 400 MiB.
  - The blueprint context gets the bound image, and container revisions may have
    no capabilities.
  - The selector offers only `container-web-service-v1` for an image (prompt v5).
  - No bytes are staged for the plan build.
- **Manifest v24.** It carries `container_image`: bucket, key, version, sha256,
  size, manifest digest, revision and commit. The artifact store requires it to
  match the proposal's pinned digest. The worker recomputes it from the staged
  input, and the apply contract validates it.
- **Apply.**
  - The workspace restores the archive by exact version to `customer-image.tar`.
  - It re-verifies sha256, size and image manifest, and removes a mismatched file.
  - A teardown skips the restore.
  - The apply CodeBuild role may read `.../image.tar` in the state bucket.
- **Receipts** also record `source_repository`.

## Acceptance criteria
- A container revision plans with its own image digest. The approved manifest
  binds the exact archive version.
- Apply refuses any archive other than the approved one.
- Lambda plans are unchanged (manifest v23).

## Acceptance status
Met in tests; the hosted cycle follows the deploy.

## Tests / validation performed
- Full suite, lint, pyright, openapi-check, terraform-validate.
- New `tests/test_container_image_plan_path.py` (19 tests).

## Evidence files produced
None.

## Boundaries
- One public web container, with no data services.
- HTTPS health and teardown verification for containers come next.

## Follow-up work
- Container health gate and teardown kinds.
- Frontend support.
- Hosted certification.
