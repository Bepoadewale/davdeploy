# Execution readiness matrix

> **Historical, superseded on 27 December 2026.** This page records an earlier state. Customer deployments now run end to end for every blueprint; see [implementation status](../IMPLEMENTATION_STATUS.md) and the [backlog](../../CODEX_BACKLOG.md).

Audit originally captured 2026-11-04 at backend main commit `c2c6279` (PR #315). Current hosted deployment evidence is updated below; dated entries that follow remain historical where explicitly stated. App Runner remains the only enabled customer renderer; the Lambda, S3 and DynamoDB renderer routes remain gated off.

## Current backend source and deployment — 2026-11-14, after PR #408

Backend source `main` is commit `aa8d3d0ee1329da14f5fea32053e8a0970049bee` (PR #408); PR #409 adds regional S3 pricing and remains unmerged.
The deployed control-plane release remains PR #405, source commit
`74016e70aa7a702ebf3338cf1fbb43d4f563a838`, deployed to account `654654474502`, region
`us-east-1`, by protected plan
[43565505292](https://github.com/Bepoadewale/davdeploy/actions/runs/43565505292)
and exact saved-plan apply
[43566319945](https://github.com/Bepoadewale/davdeploy/actions/runs/43566319945).
The plan applied 0 additions, 9 updates, and 0 destroys or replacements;
database migration verification passed. Six `davdeploy-*` Lambdas share
deployed `CodeSha256` `oN2XezDmrH9YrIQVe47NZG9IsfSeI+zOd4tJIXMU2Kw=`; the API
is Active and `/healthz` returned HTTP 200. Plan runner, plan review, role
verification, credential broker, and tenant-state API flags are enabled. This
is control-plane release evidence, not evidence that a customer plan or
workload has run. Merged PR #407 prices explicitly sized EBS gp3. Merged PR #408 binds typed
S3 usage assumptions to immutable revisions and the saved-plan contract. Draft
PR #409 adds regional pricing for supported S3 Standard storage, requests, and
internet egress using conservative unit rates; unsupported S3 settings and
other material resources remain approval blockers. These source changes are
not deployed; no AWS workload mutation has occurred.

Current source includes the Nova intent scope guard
(PR #377), RDS planner metadata access (#371–#372), actual-plan denial of
unbound Secrets Manager value-read permissions (#374), PR #379's bounded
regional EC2 metadata reads for proposed VPCs, subnets, and security groups,
and PR #393's saved-plan manifest binding for proposed health, recovery, cost
assumptions, and limitations. PR #397 stores the exact plan-time
generated configuration, lockfile, and initialized Terraform workspace as a
separate encrypted/versioned artifact; approval verifies it beside the exact
saved plan. PR #397 does not add or enable customer apply. Those proposal
requirements are marked `PROPOSED_UNVALIDATED_NOT_EXECUTED`; they are not
health observations or pricing evidence.

PRs #401 and #402 add network ACL ingress and EC2 metadata checks; PR #404 adds
EKS managed-node IMDSv2 validation to the
deterministic actual-plan policy. The EKS check requires an explicit
same-plan launch template and denies an EKS node group whose metadata settings
cannot be verified there. These checks are deployed to the control plane;
synthetic tests and GitHub-hosted CI passed, but no customer plan has exercised
them. ACL topology/reachability, broader EKS security, and hosted EKS planning
remain uncovered.

The current control-plane release and the isolated plan-only runner are
deployed; Nova plan review, runner, credential broker, role verification and
state API gates are enabled, while hosted certification is disabled. PR #381's
immutable `8c5d…` customer role template is published, and the previous
`f3d9…` URL remains available. PR #392's disposable IAM policy simulation
passed selected allow/deny cases and its exact test stack was deleted; a real
customer connection, broker assumption, and account-effective permissions
remain unverified. Out-of-scope intent requests receive a fixed HTTP 422
explanation and are not stored as workload intents; DavDeploy is not a
general-purpose question-answering assistant. Two bounded synthetic Bedrock
checks distinguished stock advice from a stockbroking-app deployment; this is
not a broad model-quality evaluation.

The bounded RDS-managed secret ARN contract (#367) still does not retrieve
customer secret values or grant runtime secret reads. Managed-policy
attachments whose contents are unavailable remain review-required. Frontend
PR #102 remains draft/local-fixture work without an authenticated production
customer journey. No Nova-generated customer plan or workload has been
applied, operated, health-checked, recovered, or destroyed. Deployment evidence
is in `docs/test/test406.md`; PR #393 source evidence is in
`docs/test/test393.md`, and PR #397's isolated local verification is in
`docs/test/test397.md`.

## Historical hosted release — 2026-11-12, PR #381 source

Backend commit `a12205972cc124d08d85845f30c9b574f7cf87fd` was deployed through
protected plan [43260003885](https://github.com/Bepoadewale/davdeploy/actions/runs/43260003885)
and exact saved-plan apply
[43261766144](https://github.com/Bepoadewale/davdeploy/actions/runs/43261766144),
GitHub deployment `7743511328`. The plan was complete/applyable with no errors:
0 additions, 6 in-place Lambda package updates, 0 destroys/replacements, and
0 drift. The apply verified its saved-plan manifest and digest and completed
database migrations successfully.

All six control-plane Lambdas are Active/Successful with common
`CodeSha256=6B3DVTL6dXaQ6K5leePzfmckPO+2/3BTKenPHpBOoqQ=`; `/healthz` returned
HTTP 200 in AWS account `654654474502`, region `us-east-1`. The API runtime
reports the Nova plan runner, credential broker, plan reviews, Terraform state
API, and hosted certification disabled; only plan-role trust/account
verification is enabled. The published customer template has not been installed
in a customer account, and no authenticated customer intent request or customer
workload journey was executed by this release. See
[`test382.md`](../test/test382.md).

## Historical hosted release — 2026-11-12, PR #375 source

Backend commit `7722ea339fd03dd6c137d28b5702b67bc5c42671` was deployed through
protected plan [43166003130](https://github.com/Bepoadewale/davdeploy/actions/runs/43166003130)
and exact saved-plan apply
[43167867502](https://github.com/Bepoadewale/davdeploy/actions/runs/43167867502),
deployment `7730096971`. The plan was complete/applyable with no errors: 0
additions, 6 in-place Lambda package updates, 0 destroys/replacements, one
reported drift item, and 8 output changes. The drift was the already-configured
`davdeployPlan-*` role-verification statement in the API role's observed inline
policy; the planned role and policy resources were no-ops. The saved-plan
manifest SHA-256 was
`6d09462f38186ce1f2f857c107edac085dc99e54bdbde3c5d093f7c7629ebb1f`. Apply
verified the saved-plan manifest and digest, and database migrations passed.

All six control-plane Lambdas are Active/Successful with common
`CodeSha256=rDLJBuzr4P+pnynzB1bJUTU2kqzW5c3IL5I9DEd3lCY=`; `/healthz` returned
HTTP 200 with `{"status":"ok","product":"davdeploy"}` in AWS account
`654654474502`, region `us-east-1`. Plan-role trust/account verification is
enabled, limited to `davdeployPlan-*`, nonempty external IDs, and
`davdeploy-plan-verify-*` role sessions. The Nova plan runner, credential
broker, plan reviews, Terraform state API, and hosted certification remain
disabled. No customer role is installed or verified; no customer plan,
workload, health check, recovery, or teardown occurred. See
[`test376.md`](../test/test376.md).

## Historical hosted release — 2026-11-12, PR #367

Backend main commit `0481696d8a9aa1c73d789b2076a23f9c07ccc1fb` (PR #367) was
applied by protected Terraform plan
[43138701232](https://github.com/Bepoadewale/davdeploy/actions/runs/43138701232)
and exact saved-plan apply
[43139500663](https://github.com/Bepoadewale/davdeploy/actions/runs/43139500663),
deployment `7726355215`. The plan reported 0 additions, 6 in-place Lambda
package updates, 0 destroys/replacements, 0 drift, and 8 output changes. The
saved-plan manifest SHA-256 was
`724071565858a91b690b747553ababe317be73e76b108c457e3aa5dcdfeb64b3`; a streamed
hash of the stored saved plan matched. Migration verification passed. All six
Lambdas are Active/Successful with common
`CodeSha256=3TnyyXXSTrbTMpuDmE/4P302+IMHdJIX+dW86M9WbPc=`; `/healthz` returned
`{"status":"ok","product":"davdeploy"}` in account `654654474502`, region
`us-east-1`. Nova runner, role verification, credential broker, plan reviews,
state API, and hosted certification flags remain false. Legacy cloud plan/apply
remain true and are not Nova gates. This deployed code still does not run a Nova
customer plan or workload. Release evidence: [`test368.md`](../test/test368.md).

## Historical hosted release — 2026-11-11, PR #361

Backend `main` commit `5775d766584f31f8a31b6b22e8e523b4e8a3f257` (PR #361) was
applied by protected Terraform plan
[43111051028](https://github.com/Bepoadewale/davdeploy/actions/runs/43111051028)
and exact saved-plan apply
[43112125588](https://github.com/Bepoadewale/davdeploy/actions/runs/43112125588),
deployment `7722764924`. The reviewed plan reported 0 additions, 6 in-place
Lambda package updates, 0 destroys, 0 replacements or other changes, 0 drift,
and 8 output changes. Migrations passed after one retry while Aurora resumed.
All six Lambdas are Active/Successful and share
`CodeSha256=29j5jv6Gefv883KmJnN2DyKTo8VH9Ma8pck8uE63AHQ=`. Read-only identity was
account `654654474502` in `us-east-1`; `/healthz` returned
`{"status":"ok","product":"davdeploy"}`. PR #361 adds fail-closed RDS
backup-retention validation, review when an RDS DB instance disables automated
backups, and review or denial for RDS deletes/replacements according to final
snapshot settings. Nova runner, role verification, credential broker,
Terraform state API, plan reviews, and hosted certification remain `false`.
Legacy cloud-execution, `ALLOW_CLOUD_PLAN`, and `ALLOW_CLOUD_APPLY` remain
`true`; they are not Nova plan/apply gates. No Nova customer plan or workload
was applied, operated, health-checked, or certified. Release evidence:
[`test361.md`](../test/test361.md).

## Historical hosted release — 2026-11-11, PR #359

Backend `main` commit `d734547a0551e85c5eafcc7349561e3ea7790589` (PR #359) was
applied by protected Terraform plan
[43098415855](https://github.com/Bepoadewale/davdeploy/actions/runs/43098415855)
and exact saved-plan apply
[43101777948](https://github.com/Bepoadewale/davdeploy/actions/runs/43101777948),
deployment `7721332861`. The reviewed plan reported 0 additions, 6 in-place
Lambda package updates, 0 destroys, 0 replacements or other changes, 0 drift,
and 8 output changes. Migrations passed. All six Lambdas were Active with
successful updates and shared
`CodeSha256=vg52ZDcTSAhZ3hK7dra2Ou7oExSdzGDPjMBjoNQe4ZM=`. Read-only identity was
account `654654474502` in `us-east-1`; `/healthz` returned
`{"status":"ok","product":"davdeploy"}`. The deployment included PR #359's
exact state-backed ownership for untaggable API Gateway routes. No Nova
customer plan or workload was applied, operated, health-checked, or certified.
Release evidence: [`test359.md`](../test/test359.md).

## Historical hosted release — 2026-11-11, PR #358

Backend commit `4de1022592fdf65cdd38f32386cbccbce5a40071` (PR #358) was applied
by protected plan `43088843169` and exact saved-plan apply `43091195912`,
deployment `7720114909`. Its plan reported 0 additions, 6 in-place Lambda
updates, 0 destroys, no drift, and 8 output changes. Migrations passed. All
six Lambdas were Active/Successful with
`CodeSha256=ow5dokRWRp4rsyxb3NnPpkjIfil1xps+G4/OwLcgV9g=`; `/healthz` returned
`{"status":"ok","product":"davdeploy"}`. Nova execution gates remained off.
PR #358 added actual-plan API Gateway route authorization policy. Evidence:
[`test358.md`](../test/test358.md).

## Historical hosted release — 2026-11-11, PR #356

Backend `main` commit `11e66e878933a69638128a8bab80115c051d230a` was applied
by protected Terraform plan [43081890092](https://github.com/Bepoadewale/davdeploy/actions/runs/43081890092)
and apply [43082767507](https://github.com/Bepoadewale/davdeploy/actions/runs/43082767507),
deployment `7718925708`. Saved-plan manifest SHA-256:
`e6b6babaa01f0e4ebcf2b30023231e47e45f2edc2c142ff71a905bcc005efecf`.
Reviewed summary: 0 additions, 6 in-place Lambda updates, 0 destroys, no drift,
and 8 output changes. Migrations passed; all six Lambdas were Active and
Successful with `CodeSha256=qdnufg4s7uxN9qJyxhyWs8rD/GXgt+PzXeKlKLYyt3g=`;
`/healthz` returned HTTP 200. The Nova plan runner, customer-role verification,
broker, plan reviews, state API and hosted certification remained false or
absent. No customer Nova plan/workload was created, applied, operated, or
certified. Full release evidence is in [`test356.md`](../test/test356.md).

### PR #359 initial plan attempt and successful retry

PR #359 merged as `d734547a0551e85c5eafcc7349561e3ea7790589` after all seven
final-head checks passed (PR run `43093754779`; merged-main run
`43094436034`). Its first rollout attempt `43095354497` ended
`startup_failure` with no job or Terraform execution. The successful retry is
plan `43098415855` and apply `43101777948`, recorded above. The first attempt
was not treated as a plan or deployment.

## Historical hosted release — 2026-11-11, PR #351

Backend commit `512c9a89c977a338a839f5496d8273380cd39eb8` (PR #351) was
applied by protected Terraform plan [43054392241](https://github.com/Bepoadewale/davdeploy/actions/runs/43054392241)
and apply [43056460175](https://github.com/Bepoadewale/davdeploy/actions/runs/43056460175), deployment `7715227677`. The exact saved plan manifest digest was `e6ce53b3200b3b27bd7fab14d897843aaf2d546f3e57c344e857a3c1ee8c04aa`. The plan updated six Lambda functions in place, with 0 additions and 0 destroys; database migration verification passed. Read-only checks confirmed all six functions Active with successful updates and common `CodeSha256` `kQ4bt+RXAYn9up4SM+dR8qlXdqxnz33YIW/Oprv10Mg=`, and `/healthz` returned HTTP 200. PR #351 exposes a customer-safe plan-role setup readiness hint in the connection API. Runtime values for plan runner readiness, role verification, the credential broker, Terraform state API, and plan reviews remain `false`; the hint does not attest effective customer permissions or enable planning. The plan-role setup path remains unavailable until the required runtime gates and configuration are deliberately enabled and a customer role is verified. No Nova customer plan or workload has been created, applied, operated, or certified.

Earlier the same day, backend commit `a533d131b50add04b9a9d3501ebba07d76ffbd52` (PR #348) was applied by protected Terraform plan [43033942614](https://github.com/Bepoadewale/davdeploy/actions/runs/43033942614) and apply [43034517260](https://github.com/Bepoadewale/davdeploy/actions/runs/43034517260). The plan reported 2 additions, 7 in-place changes, and 0 deletions. Apply used that exact saved plan and verified database migrations. All six Lambda functions were Active with successful updates and shared deployed `CodeSha256` `JfulBnszTNX+JkZ2iUZG31R9QYwlYbu+0Gl0jxRq8YA=`, matching the versioned control-plane artifact from that commit (S3 version `HxTxhux_5PFgg4SriG5okf4dh85FAcmY`). `/healthz` returned HTTP 200. The credential route and integration were deployed, but live flags for the broker, plan runner, plan-role verification, state API and plan reviews were all `false`. PR #349 later merged a workflow variable mapping with a `false` default; it did not change the deployed Lambda package. The dedicated versioned SSE-KMS state bucket remains provisioned, and the API Lambda has no access to Terraform state objects. PRs #333/#334 plan-history APIs, #340's bounded plan-role metadata-read/session-policy contract, and #346's paginated customer revision-history API are deployed in control-plane code. PR #344 published the versioned f3d9e1 customer plan-role template and retained the previous 7e setup URL; the protected control-plane URL points to f3d9e1. The template has not been installed for a customer, and effective customer permissions are not attested. The new #346 API was not called with an authenticated customer identity; the customer history UI has not integrated it. No Nova customer plan or workload has been applied, operated, or certified.

Current Nova source includes the isolated CodeBuild plan boundary (#324), durable plan requests (#325), customer plan-role contract (#326), pinned initial planner (#328), remote-state API and isolated-state wiring (#331–#332), tenant-scoped run history (#333–#334), the fixed customer plan-access profile (#340), paginated customer revision history (#346), the run-scoped credential broker (#348), and actual-plan hardening for IAM, SQS, Lambda invocation, API Gateway routes, RDS retention and DynamoDB recovery (#353, #355–#356, #358–#359, #361, #363). PRs #371 and #372 add exact RDS DB/cluster/cluster-instance/subnet-group planner metadata access. PR #379 adds four region-bounded EC2 metadata reads for proposed VPCs, subnets, and security groups; that code is deployed, but its role template has not been installed in a customer account. Routes, internet gateways, NAT, and VPC endpoints remain unsupported in the plan role profile. PRs #363, #365, #367, #401, #402 and #404 are deployed in the control plane; PR #369 enabled plan-role trust/account verification. PR #365 rejects common literal secrets; #367 supports only a bounded RDS-managed secret ARN reference contract. Neither provides tenant-scoped customer secret lookup or runtime secret retrieval. The bounded protected plan-log summary is deployed (#354). Read-only AWS inspection on 2026-11-14 confirms plan reviews, the plan-only worker, role verification, credential brokerage and tenant state API gates are enabled; hosted certification remains disabled. This is gate configuration only: account `654654474502` has no `davdeployPlan-*` customer role, no real customer role assumption or effective-permission verification has been proven, and tenant-specific remote-state operation has not been validated by a customer plan. PR #399 remains a draft with source-only exact artifact restoration and state-scope checks; it has no complete apply dispatcher/project and is not deployed. The runner remains non-approvable: merged PR #407 implements EBS gp3 pricing, merged PR #408 binds S3 usage assumptions to immutable revisions, and merged PR #409 prices proposal-wide S3 Standard usage for supported plain buckets. Draft PR #410 adds revision-bound Standard/FIFO SQS request pricing; databases, compute, networking, unsupported S3/SQS behavior and other material resources still block approval. Source `main` is at `024a7b1` plus open PR work; the deployed backend remains PR #405 and no Nova customer role or workload has been run, applied, health-checked, recovered, or destroyed. PR #377's scope guard is deployed, but no authenticated customer intent journey has been exercised. PR #313 closed unmerged and is superseded by #314; closed PR #318 was a pricing prototype superseded by the merged #407 implementation.

## Hosted deployment evidence

PR #270 was deployed by Terraform apply run [41671744510](https://github.com/Bepoadewale/davdeploy/actions/runs/41671744510). The reviewed plan applied 0 creates, 7 updates and 0 destroys. The workflow reported database migrations complete. A read-only AWS query then showed `davdeploy-api` active with a successful update and the executor package pinned to commit `93c895e`. The live CodeBuild project buildspec invokes `scripts/customer-workload-dispatcher.sh`.

An unauthenticated request to `https://api.davdeploy.tech/health` returned HTTP 401. This endpoint is protected by the edge origin header and normal authorization. That probe does not establish application health; use the deployed status/health path with its required origin and auth context.

On 2026-11-03, `https://api.davdeploy.tech/healthz` returned HTTP 200 with
`{"status":"ok","product":"davdeploy"}` through the Cloudflare edge. AWS
reported `davdeploy-api` Active with LastUpdateStatus Successful; its deployed
release is now commit `2d77ee2206a425813b8169eed460aff9b5634dc2`, deployed by
Terraform plan run [41716352953](https://github.com/Bepoadewale/davdeploy/actions/runs/41716352953)
and apply run [41716835229](https://github.com/Bepoadewale/davdeploy/actions/runs/41716835229).
The plan applied 0 creates, 6 in-place Lambda package changes and 0 destroys;
database schema version 24 is deployed. PRs #277, #278 and #280 are now deployed.
PRs #283–#285 are also included in the hosted release, with the serverless
certification gate disabled and its workspace allowlist empty.

## Execution summary

| Layer | Current evidence | State |
|---|---|---|
| Natural-language planning and typed architecture catalogue | 26 `ArchitectureModule` definitions in `module_catalogue.py` | Implemented; planning inputs/pricing still include fixtures |
| Model-generated Terraform | Typed proposal and provider-schema checks; fixed initial planner; tenant plan-request/history APIs; saved-plan and approval contracts; exact plan-time workspace artifact with approval verification (#397); isolated CodeBuild boundary; dedicated encrypted state storage; proposal-scoped customer plan access; actual-plan policy hardening for IAM, SQS, Lambda invocation, API Gateway route authorization, RDS retention/final snapshots, DynamoDB recovery, network ACL ingress, EC2 metadata and bounded EKS node metadata (#314, #324–#334, #340, #353–#356, #358–#359, #361, #363, #401–#402, #404); typed secret input/output constraints (#365, #367); bounded RDS planner metadata access (#371–#372); unbound Secrets Manager value-read denial (#374); Nova intent scope boundary (#377); bounded VPC/subnet/security-group metadata reads (#379) | PR #397's encrypted workspace artifact is deployed but does not add or enable customer apply. PR #379's metadata code is deployed but its customer role template is not installed or permission-verified. PR #377 rejects out-of-scope intent requests but does not prove an authenticated customer journey. Plan runner, plan review, credential broker, role verification and tenant-state API gates are enabled. Merged PR #407 prices explicitly sized EBS gp3; merged PR #408 binds customer S3 usage assumptions to immutable revisions; merged PR #409 prices supported S3 usage; draft PR #410 prices Standard/FIFO SQS request units. Incomplete material costs still block approval. The deployed backend remains PR #405; no customer role is installed or verified, and customer apply, workload health, recovery or destroy is not proven. See `docs/test/test406.md` and the in-progress `docs/test/test410.md`. |
| Internal Terraform implementation registry | 30 `ModuleImplementation` entries in `module_implementations.py` | Catalogued; entries default disabled |
| Renderer registry | `aws-managed-application` enabled; `aws-serverless-api`, `aws-file-storage` and `aws-nosql-data` disabled | One customer renderer enabled; S3 and DynamoDB renderer routes remain gated; PR #303's allowlist correction is included in the November 10 backend release |
| CodeBuild dispatcher | Fixed registry mapping; unknown, disabled, malformed, unresolved input bindings, repeated renderer types and shared Terraform state roots fail closed. PR #297 aligns adapter identity/reference fields; #298 adds dependency-ready one-node scheduling; #299 adds the gated S3 dispatch mapping; #300 adds a validated S3 bucket input for Lambda; #301 adds the gated DynamoDB dispatch route; #302 adds its `table_name` input; #303 corrects the source allowlist for that input. | #303 is deployed with renderer gates still disabled; live composed lifecycle remains unproven |
| Customer workload execution | Existing App Runner plan/apply/observe/destroy path | Controlled pilot; not a general composed engine |
| Durable module-instance outcomes | PRs #277/#278/#280 deployed; #287 adds operation-specific evidence, #289 validates serialized graphs, #290 computes dependency waves, #291 persists per-module outcomes, #293 separates type and instance identity, #294 adds typed input references, #295 validates typed outputs, #296 stores exact CodeBuild identity per module instance, #297 persists normalized renderer outputs, and #298 schedules dependency-ready work | Older rows/leases deployed by apply run [41716835229](https://github.com/Bepoadewale/davdeploy/actions/runs/41716835229); current backend code through #334 is included in apply run [42902934302](https://github.com/Bepoadewale/davdeploy/actions/runs/42902934302) |
| Worker claim and recovery | PR #280 adds conditional one-owner claims, persisted lease version/token/expiry, heartbeats, and `RECONCILIATION_REQUIRED` after uncertain outcomes | Merged as `ef60ac3` and deployed by apply run [41716835229](https://github.com/Bepoadewale/davdeploy/actions/runs/41716835229); never blindly replays an uncertain apply/destroy |
| Lambda + HTTP API | Isolated AWS HTTP 200 and teardown in `docs/test/test268.md`; PR #284 adds an allowlisted typed hosted-certification lifecycle | Hosted code path in progress; feature is off by default; no hosted AWS lifecycle evidence yet |
| Lambda project isolation | PR #275; local clean-room evidence in `docs/test/test275.md` | State, saved plans, artifact/result keys, names and tags now include connection/project scope; hosted execution remains disabled |
| Multi-module composition | Typed graph validation, operation-aware dispatch-wave selection, per-module outcomes, typed references, exact CodeBuild callback identity, safe renderer output mapping, durable one-ready-node scheduling, gated S3/DynamoDB renderers, and S3/DynamoDB inputs to Lambda are merged | PRs through #303 are deployed; repeated renderer state isolation and composed AWS workload evidence remain absent |
| Browser, CLI and MCP lifecycle parity | Shared plan/history APIs exist. Frontend PR #102 locally presents paginated plan history and latest Nova run status, but remains draft/unmerged/unreleased and does not provide authenticated production or lifecycle completion evidence. | Partial; CLI/MCP parity, hosted customer plan status and apply/health/recovery/destroy journey remain unproven |
| Eight certification scenarios | Scenario catalogue, plan-only Terraform runner and selected isolated AWS service tests | None proves the Nova hosted customer lifecycle. Real composed application create/invoke/observe/update/failure recovery/destroy/independent absence remains outstanding |

## Architecture catalogue (26)

The stage reflects the planner catalogue, not an execution entitlement. Except for `aws-managed-application`, no entry is an enabled hosted renderer through CodeBuild.

| Module | Catalogue stage | Hosted renderer / evidence |
|---|---|---|
| `aws-observability` | catalogued | No module renderer |
| `aws-secrets-config` | catalogued | No module renderer |
| `aws-edge-https` | planning | No module renderer |
| `aws-static-web` | planning | No module renderer |
| `aws-serverless-api` | planning | Isolated renderer certified; hosted execution disabled |
| `aws-managed-application` | pilot | Enabled App Runner renderer; per-workload evidence still required |
| `aws-container-service` | planning | No module renderer |
| `aws-virtual-machine-service` | planning | No module renderer |
| `aws-kubernetes-platform` | planning | No module renderer |
| `aws-identity` | catalogued | No module renderer |
| `aws-relational-data` | catalogued | No module renderer |
| `aws-nosql-data` | catalogued | PR #301 adds a gated DynamoDB renderer; PR #302 adds its typed API input; PR #303's dispatcher allowlist fix is deployed; no hosted AWS lifecycle evidence |
| `aws-file-storage` | catalogued | PR #299 adds a gated private S3 renderer; no AWS lifecycle evidence |
| `aws-jobs-events` | catalogued | No module renderer |
| `aws-realtime` | catalogued | No module renderer |
| `aws-search` | catalogued | No module renderer |
| `aws-payments-webhooks` | catalogued | No module renderer; third-party payment integration needs provider setup |
| `aws-ai-retrieval` | planning | No customer renderer; underlying service certification is not composed execution |
| `aws-managed-ml` | catalogued | No customer renderer; underlying service certification is not composed execution |
| `aws-cpu-inference` | planning | No module renderer |
| `aws-gpu-inference` | planning | No module renderer |
| `aws-data-analytics` | catalogued | No module renderer |
| `aws-stream-processing` | catalogued | No module renderer |
| `aws-media` | catalogued | No module renderer |
| `aws-private-connectivity` | catalogued | No module renderer |
| `aws-backup-recovery` | catalogued | No module renderer |

## Terraform implementation registry (30)

These entries identify resource roots or module paths. None is automatically a complete customer lifecycle renderer. Underlying real AWS test evidence is recorded in the individual `docs/test/` files and does not prove hosted orchestration.

| Implementation | Terraform path | Hosted lifecycle |
|---|---|---|
| `aws-dns-zone` | `modules/dns-zone` | none |
| `aws-acm-certificate` | `modules/acm-certificate` | none |
| `aws-kms-key` | `modules/kms-key` | none |
| `aws-parameter-config` | `modules/parameter-config` | none |
| `aws-feature-flags` | `modules/feature-flags` | none |
| `aws-s3-private-storage` | `modules/artifacts` | none |
| `aws-cloudfront-delivery` | `modules/cloudfront-delivery` | none |
| `aws-api-gateway-http` | `modules/api-gateway-http` | none |
| `aws-lambda-service` | `modules/lambda-service` | none |
| `aws-ecr-image` | `modules/ecr` | none |
| `aws-aurora-postgres` | `modules/aurora-postgres` | none |
| `aws-dynamodb-table` | `modules/dynamodb-table` | none |
| `aws-elasticache-redis` | `modules/elasticache-redis` | none |
| `aws-opensearch` | `modules/opensearch` | none |
| `aws-efs-shared-storage` | `modules/efs-shared-storage` | none |
| `aws-sqs-queue` | `modules/sqs-queue` | none |
| `aws-eventbridge-bus` | `modules/eventbridge-bus` | none |
| `aws-step-functions` | `modules/step-functions` | none |
| `aws-sns-notifications` | `modules/sns-notifications` | none |
| `aws-ses-email` | `modules/ses-email` | none |
| `aws-bedrock-runtime` | `modules/bedrock-runtime` | none |
| `aws-bedrock-knowledge-base` | `modules/bedrock-knowledge-base` | none |
| `aws-sagemaker-endpoint` | `modules/sagemaker-endpoint` | none |
| `aws-kinesis-stream` | `modules/kinesis-stream` | none |
| `aws-batch-compute` | `modules/batch-compute` | none |
| `aws-eks-cluster` | `modules/eks` | none |
| `aws-ec2-autoscaling` | `modules/ec2-autoscaling` | none |
| `aws-vpc-private-network` | `modules/vpc` | none |
| `aws-site-to-site-vpn` | `modules/site-to-site-vpn` | none |
| `aws-multi-region-dns` | `modules/multi-region-dns` | none |

## Legacy renderer compatibility context

The standalone `infrastructure/terraform/customer-workload-serverless-api` root has isolated AWS evidence, but its `aws-serverless-api` renderer is disabled for ordinary hosted customer execution. PR #275 adds project isolation; PR #284 adds a certification-only API lifecycle guarded by a disabled-by-default flag and explicit workspace allowlist. It remains unproven in hosted AWS. PR #299 adds a separately gated private S3 renderer; it is not customer-enabled and has no real AWS lifecycle evidence. PR #300 adds a single typed S3 bucket-name input and scoped Lambda policy, but it does not enable customer execution. PR #301 adds a gated DynamoDB renderer; PR #302 adds the table-to-API binding; PR #303's dispatcher allowlist correction is deployed. App Runner remains the only generally enabled customer renderer. No hosted AWS lifecycle evidence exists for these gated renderers.

## Active Nova-led work that remains

The generated actual-plan policy has a narrow merged-source IMDSv2 check for
planned `aws_instance`, `aws_launch_template`, and
`aws_launch_configuration` resources. It also requires planned regional
`aws_ec2_instance_metadata_defaults.http_tokens = "required"`; this resource
sets defaults and is not an enforcement control, so launch-specific values
still require checks. Merged-source PR #404 also requires each planned EKS
managed node group to reference exactly one same-plan launch template that is
subject to the IMDSv2 check. These source rules do not cover pod metadata
isolation, Kubernetes RBAC, cluster endpoint exposure, all Auto Scaling
behavior, or all compute resources. Evidence is in PRs #402 and #404; it is
synthetic/local and GitHub CI evidence, not hosted customer execution.

1. Install and verify the versioned plan-role template in an authorized test/customer account; keep role trust/account verification separate from effective-permission claims. PR #369 enabled the trust/account verification gate, but customer installation and effective-permission evidence are still absent.
2. Inject tenant-scoped remote state through the isolated state API and plan worker, with locking, verified identity and artifact boundaries; current infrastructure storage exists, but runtime access and worker dispatch remain disabled.
3. Expand trusted, region-specific pricing and usage assumptions before exact-plan approval. Merged PR #407 prices explicitly sized EBS gp3; merged PR #408 binds S3 Standard usage assumptions to immutable revisions; draft PR #409 adds conservative price evidence for supported S3 Standard storage, request, and internet egress. Database, queue, other transfer, unsupported S3 dimensions and other material costs remain unpriced; no customer plan is approvable.
4. Safely enable and prove hosted Nova planning end to end, including Nova generation, validation, saved plan, plan history and useful failure reporting.
5. Add a separately authorized apply worker that verifies and consumes the exact approved saved plan and the workspace artifact preserved by PR #397, with durable identity, leases, idempotency, restart reconciliation, bounded retries and exact state/artifact scoping. Keep apply gated until complete regional pricing and exact cost-bound approval are available.
6. Execute the bounded typed health assertions introduced by PR #395; persist observed results, then add update and failure recovery, data-recovery evidence, exact destroy and independent absence checks. The current contract does not run probes or certify health.
7. Run composed application scenarios through the hosted Nova path and align browser, CLI and MCP with the same lifecycle. Existing isolated AWS tests are reusable evidence, not proof of hosted customer execution.

See `docs/test/test268.md` and `docs/tickets/ticket270.md` for legacy pilot evidence and boundaries.

The technical PR evidence is recorded in PR tickets and `docs/test/` files; latest state-storage rollout evidence is in `docs/tickets/ticket337.md`, `docs/test/test337.md`, `docs/tickets/ticket338.md`, and `docs/test/test338.md`.

## Latest hosted Nova plan-only control-plane release — 2026-11-13

Backend `main` commit `ae9ec4450d527141081e95707a1c3ee05126b683` (PR #390)
was deployed through protected plan
[43388286514](https://github.com/Bepoadewale/davdeploy/actions/runs/43388286514)
and exact saved-plan apply
[43389226372](https://github.com/Bepoadewale/davdeploy/actions/runs/43389226372).
The reviewed plan reported 1 addition, 8 in-place changes, and 0 destroys or
replacements; migrations passed. Read-only verification confirmed the API
Lambda Active/Successful, its fixed StartBuild override-deny managed policy
attachment, and `/healthz` HTTP 200 in account `654654474502`, region
`us-east-1`. The API CodeSha256 is
`E1O6BxLyyxTN/epgvT0pyCkQU1bE4QXi+drUAp+cE+I=`. The isolated plan-only
CodeBuild project uses the fixed service role and pinned runner release.
Hosted Nova plan reviews, runner, credential broker, role verification, and
state API gates are enabled; hosted certification remains disabled. A
disposable plan-only role passed IAM policy simulation for selected metadata
reads and explicit denials, then its exact stack was deleted. This does not
prove a real role assumption or account-effective permissions. No customer
plan, workload, health check, recovery, apply, or teardown occurred. Complete
pricing evidence and final cost-bound plan approval remain unavailable.
Evidence: [`test391.md`](../test/test391.md) and
[`test392.md`](../test/test392.md).
