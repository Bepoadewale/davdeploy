# test806 — feat: per-blueprint AWS provider pins and a verified OCI image pusher

Date: 2026-12-25

Execution type: real AWS execution, as recorded in the PR's verification report

Customer repository: `Bepoadewale/fitness-backend`

Commit: `f0e34fbaa3e5ac8bd0173cae253f5462e6463239` (merge of `feat/provider-pins-and-image-archive` into `main`)

AWS account: `654654474502`

AWS region: `us-east-1`

This report was written after the merge from PR #806's verification report; the PR is the primary record.

## Resources created

- Live spike in 654654474502 with provider 6.75.0: Terraform created the ECR repository, then a `local-exec` step ran `python -m davdeploy.container_image_archive`. It pushed the 60 MB fitness-backend image with its digest unchanged (`sha256:5109d629…`).

## Commands executed

- New tests:
  - The pins match their lockfiles, and ECS Express selects 6.x.
  - Untrusted version and lockfile pairs are refused.
  - Tampered, foreign-platform, multi-manifest, unexpected-entry and oversized archives are refused.
  - A push keeps the digest and skips blobs already present.
- `pytest`: 2,793 passed. `make lint`, `pyright` and `terraform-validate` pass.
- Live spike in 654654474502 with provider 6.75.0: Terraform created the ECR repository, then a `local-exec` step ran `python -m davdeploy.container_image_archive`. It pushed the 60 MB fitness-backend image with its digest unchanged (`sha256:5109d629…`).

## Observed result

- `terraform_data.image: Creation complete after 4m29s`, uploading from a home connection, so CodeBuild will be much faster.

## Teardown

No teardown recorded in the PR.

## Final boundary

- No blueprint uses the 6.x pin yet, so there is no hosted plan with it yet.
