# test962 — backend Release 1

Date: 2026-12-30
Execution type: hosted canary, protected Terraform plan and apply; hosted plan smoke pending
Customer repository: none selected yet
Commit: `22ff2a4d2de0b9372b29259e43d205d5b82ffae9`

## Commands and outcomes

- Hosted environment canary run [52683966451](https://github.com/Bepoadewale/davdeploy/actions/runs/52683966451) passed on the same `main` commit used by the protected plan.
- Terraform plan run [52685088092](https://github.com/Bepoadewale/davdeploy/actions/runs/52685088092) passed on that commit. Its summary reports 10 updates, zero creates, zero destroys, and two IAM-role inline-policy drift records.
- Reviewed the safe plan summary: six Lambda package updates, two CodeBuild environment updates, and two IAM policy updates. The policy diff adds no IAM actions and adds no wildcard resource target.
- Verified the published immutable discovery-role template has the same SHA-256 as the checked-in template, and the Terraform-plan environment points to that object.
- Protected Terraform apply run [52685946900](https://github.com/Bepoadewale/davdeploy/actions/runs/52685946900) succeeded on the exact planned commit. The workflow verified database migrations, and a post-deployment `GET /healthz` returned `status=ok`, `product=davdeploy`.
- The hosted plan smoke request `f0dcc146-a9c3-4ef0-88e6-fd38ec7eec54` was rejected during preparation because no successful source artifact was pinned to its submitted revision. The request created no customer infrastructure. The same revision must not be retried.
- Code inspection confirmed the blocker: Nova requires a successful artifact build for the exact submitted revision, while the certification build endpoint required approval. The local change now permits only the isolated `build-artifact` phase for submitted revisions; plan, apply, health and destroy remain approval-gated.
- The code change has not yet passed CI or been deployed. No hosted smoke was retried against this local change.
- No local test suite was run.

## AWS and hosted effects

- The read-only canary made no infrastructure changes.
- The Terraform plan workflow uploaded immutable Lambda release artifacts and saved the exact production plan and manifest in the protected artifact bucket.
- The protected Terraform apply changed the saved plan's 10 in-place resource updates; it created and destroyed no Terraform resources. No customer workload was approved, applied or destroyed.

## Observed result

The current `main` commit passes the read-only environment canary, protected Terraform plan and apply. Database migrations completed and the hosted API is healthy. The published customer-discovery template and GitHub environment URL agree. Release 1 remains open until the artifact-build gate fix passes CI and is deployed, a fresh hosted plan-only request succeeds, the permission-repair flow is verified, and current product documentation matches the resulting evidence.

## Teardown

The hosted plan smoke is review-only and creates no customer infrastructure. There is no Terraform teardown for the current canary or plan. Do not remove release artifacts or saved plans as part of this test record.
