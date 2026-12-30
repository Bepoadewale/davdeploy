# test962 — backend Release 1

Date: 2026-12-30
Execution type: hosted canary, protected Terraform plan and apply; hosted plan smoke pending
Customer repository: none; smoke was rejected before Nova execution
Commit: `22ff2a4d2de0b9372b29259e43d205d5b82ffae9`
AWS account: DavDeploy control-plane account; identifier omitted from public evidence
AWS region: Hosted control-plane region; not present in the safe run summary

## Resources created

- No customer workload resources were created.
- The protected control-plane apply updated ten existing resources in place and created or
  destroyed none. The run summary identifies six Lambda packages, two CodeBuild environments and
  two IAM role policies.
- The plan workflow published immutable Lambda release artifacts and saved the protected plan and
  manifest.

## Commands executed

- Hosted canary run [52683966451](https://github.com/Bepoadewale/davdeploy/actions/runs/52683966451):
  passed.
- Terraform plan run [52685088092](https://github.com/Bepoadewale/davdeploy/actions/runs/52685088092):
  passed; ten updates, zero creates, zero destroys, two IAM inline-policy drift records. Reviewed
  policy changes added no actions and no wildcard resources.
- Protected Terraform apply run
  [52685946900](https://github.com/Bepoadewale/davdeploy/actions/runs/52685946900): succeeded;
  migrations passed and `GET /healthz` returned `status=ok`, `product=davdeploy`.
- Hosted plan smoke request `f0dcc146-a9c3-4ef0-88e6-fd38ec7eec54`: rejected during preparation
  because the submitted revision had no pinned successful source artifact. It created no customer
  infrastructure. Do not retry this same revision.
- `git diff --check`: passed. No local test suite was run.

## Observed result

The control plane is healthy on the deployed commit. Code inspection found a prerequisite cycle:
Nova requires an artifact for the exact submitted revision, while the artifact-build endpoint
previously required approval. The local change permits only the isolated `build-artifact` phase for
submitted revisions; plan, apply, health and destroy remain approval-gated. All required pull-
request CI checks passed in run
[52697040580](https://github.com/Bepoadewale/davdeploy/actions/runs/52697040580). This change has
not been deployed, and no hosted smoke was retried against it.

## Teardown

The hosted plan smoke was rejected before creating customer resources, so no customer teardown is
needed. The control-plane Terraform apply was an in-place update to existing resources; no cleanup
was required. Saved plan and release artifacts remain under their normal retention policies.

## Final boundary

No customer plan was approved, applied or destroyed. The control plane was updated and health
checked. Pull-request CI passed. The source-build gate change remains unverified in the hosted
environment until the release is deployed and a review-only hosted plan request succeeds.
