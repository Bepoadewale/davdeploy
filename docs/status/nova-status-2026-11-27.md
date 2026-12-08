# Nova status snapshot — 2026-11-27 (historical)

Moved from `CODEX_BACKLOG.md` unchanged apart from link paths. It describes the state on 2026-11-27 and is not updated.
For current Nova status, read the newest file in `docs/test/` and run `python scripts/nova_run_corpus.py --report`.


Backend `main` is
`fe02d62f123e27712fee686db05029de8b7a33af` (merged PR #559). Protected plan
`46069601185` and exact saved-plan apply `46070230500` deployed that source;
all six control-plane Lambdas are Active/Successful and match the exact versioned
release package, migrations passed, `/healthz` returned HTTP 200, and the
authenticated CLI `/api/v1/me` returned HTTP 200. The release changed only the
control plane; no Nova customer workload was applied.
PRs #507–#514 add source-only bounded Batch prices; PR #515 adds source-only
private endpoint policy. PR #517 adds backward-compatible private Fargate
networking and records a direct same-account lifecycle test: suffix `a` failed
during a queue-cleanup race, while suffix `b` ran once to `SUCCEEDED`, exit
code 0, and emitted the expected CloudWatch marker. Both exact test stacks
were destroyed and independently checked absent. AWS retains both Batch job
definitions as inactive history; the tag index still reports stale deleted
resource ARNs. This evidence covers only the recorded private Batch shape, not
Nova dispatch, cross-account execution, or a general customer workload.
See `docs/test/test517.md`.

The authenticated workspace administrator and verified same-account plan-only
connection remain available at
`3964addb-9f00-4c87-b829-2c3cd3b0b48c`. PR #559 deployed prompt v21; fresh
plan-only run `d61e0c32-0379-4bd2-a240-a7924f4e98a1` failed before artifact
creation with sanitized `incompatible_health_target` feedback identifying
`container_readiness` targeting `aws_lambda_function`. PR #560 is the current
package: provide fixed guidance to preserve application health requirements
using an already-declared compatible API or event path, without adding a
service or weakening validation. The 26/30 capability map remains the finite
scope reference. Approval, apply and destroy remain closed; no Nova customer
workload has been applied, operated, or certified.


PR #493 merged with all seven checks passing in final-head run
[45515203315](https://github.com/Bepoadewale/davdeploy/actions/runs/45515203315).
The exact `modules/parameter-config` test created a tagged synthetic Standard
`SecureString`, updated it from version 1 to 2, verified both decrypted
versions in memory without printing them, then destroyed the exact parameter.
Independent AWS reads confirmed absence; local state and saved plans are
retained with mode 600. This covers only the tested module shape, not consumer
authorization, rotation, complete cost, Nova dispatch, or workload
certification. Merged-main CI passed all seven checks in
[45516309809](https://github.com/Bepoadewale/davdeploy/actions/runs/45516309809).

PR #424's bounded Aurora pricing and PRs #425–#429's Nova provenance/schema
evidence are in backend source but are not deployed by PR #420. Cost coverage
remains partial. PR #399 merged as `ff6ffae9ab88a37facbc443dfb35efe8c11b598d`;
its apply and credential gates remain disabled in the hosted runtime. PR #413
is merged and maps all 26 architecture entries and 30 Terraform roots to
evidence; it does not establish support for every entry. PR #458 records a
direct same-account Batch retry and teardown test; it does not exercise Nova
dispatch.

PR #461 adds source-only ECR generated-plan checks and records direct same-
account creation, safety-setting verification, and teardown of the exact ECR
module root. Its empty repository is independently confirmed absent. No image
was pushed; provenance, effective scanning, pull/run behavior, and complete
ECR pricing remain open. See `docs/test/test461.md`.

PR #463 adds source-only KMS generated-plan checks requiring a known symmetric
encryption key, automatic rotation, single-Region scope, and a 30-day deletion
window. No customer-managed key was created: AWS bills these keys and requires
a 7–30 day deletion wait. Key policy, consumer binding, and root-specific
lifecycle evidence remain open. See `docs/tickets/ticket463.md`.

PR #465 adds source-only SSM parameter checks for known `SecureString`,
Standard tier, and optional KMS key identity, and explicitly pins the module
to Standard tier. It does not protect secret values in Terraform state or
prove runtime access, rotation, or lifecycle. See `docs/tickets/ticket465.md`.

PR #466 adds source-only OpenSearch plan checks for the module's bounded
single-node/10 GiB shape, VPC mode, encryption, and TLS. Effective subnet and
security-group binding, access policy, query lifecycle, and pricing remain
open. No AWS domain was created. See `docs/tickets/ticket466.md`.

PR #468 adds source-only ACM checks requiring a known domain, DNS validation,
RSA_2048, and export disabled. It does not prove domain ownership, DNS
publication, certificate issuance, or renewal. No certificate or DNS record
was created. See `docs/tickets/ticket468.md`.

PR #470 adds source-only Route 53 zone checks for a known name, no VPC
associations, and `force_destroy=false`. It does not verify ownership,
delegation, records, failover, or DNS costs. No hosted zone was created. See
`docs/tickets/ticket470.md`.

PR #471 binds each planned AppConfig environment to exactly one same-plan
application. PR #495 merged as `526d4e1`, adding the feature profile, typed
flag content, bounded rollout strategy, and revision-retention policy. Its
direct same-account rollout and rollback evidence is in
[`test495.md`](../test/test495.md); the approved seven-resource teardown and
clean-room cleanup are complete, with independent absence checks. Final-head
CI passed all seven checks in run
[45631497386](https://github.com/Bepoadewale/davdeploy/actions/runs/45631497386).
No Nova dispatch or broad customer certification is claimed. See PR
[#495](https://github.com/Bepoadewale/davdeploy/pull/495).

PR #473 adds source-only DynamoDB plan checks for known table/partition-key
identity, on-demand billing, server-side encryption, deletion protection, and
enabled point-in-time recovery. It explicitly enables deletion protection in
the bounded module; intentional future teardown needs a separate reviewed plan
to disable it. No AWS table was created. Application reads/writes, restore,
complete regional pricing, and broader DynamoDB configurations remain open.
See `docs/tickets/ticket473.md`.

PR #475 adds source-only Kinesis plan checks for a known stream name, one
provisioned shard, 24-hour retention, KMS encryption, and the AWS-managed
Kinesis key. No stream was created. The prior one-record service test still
does not prove consumer processing, replay, full pricing, or Nova dispatch.
See `docs/tickets/ticket475.md`.

PR #477 adds source-only EFS plan checks for encryption, General Purpose
performance, Bursting throughput, and TCP/2049 ingress from a security-group
source. The module does not yet prove the NFS source is bound to its mount
targets or that file access is authorized. No AWS resource or hosted
control-plane resource changed. All seven checks passed in CI run
[45341680734](https://github.com/Bepoadewale/davdeploy/actions/runs/45341680734);
merged-main CI run
[45342278085](https://github.com/Bepoadewale/davdeploy/actions/runs/45342278085)
also passed all seven checks. File read/write, tenant isolation, lifecycle,
complete EFS pricing, and Nova dispatch remain open. See
`docs/tickets/ticket477.md`.

PR #479 adds source-only ElastiCache plan checks for a sensitive Redis AUTH
token, TLS-required Redis OSS 7.1, one `cache.t4g.micro` node, and exact
TCP/6379 security-group ingress bound to the replication group's security
group. Final-head CI run
[45373475770](https://github.com/Bepoadewale/davdeploy/actions/runs/45373475770)
and merged-main CI run
[45374665792](https://github.com/Bepoadewale/davdeploy/actions/runs/45374665792)
passed all seven checks. No Redis workload was created. Client authentication,
failover, lifecycle, full pricing, and Nova dispatch remain unproven. The AUTH
token may be present in protected Terraform plan/state artifacts. See
`docs/tickets/ticket479.md`.

PR #481 binds each planned EFS mount target to a same-plan file system and
security group, requires NFS ingress on each attached target group, and denies
NFS rules aimed at unrelated security groups. It does not prove mounted file
access, authorization, lifecycle, complete pricing, or Nova execution. No AWS
or hosted control-plane resource changed. Final-head CI run
[45381617316](https://github.com/Bepoadewale/davdeploy/actions/runs/45381617316)
and merged-main CI run
[45382317009](https://github.com/Bepoadewale/davdeploy/actions/runs/45382317009)
passed all seven checks. See `docs/tickets/ticket481.md`.

PR #483 adds source-only EC2 Auto Scaling checks for
`0 <= min <= desired <= max <= 3`, one same-plan launch template with a fixed
`latest_version`, known AMI ID, `t3.micro`, and IMDSv2. Final-head CI run
[45425670662](https://github.com/Bepoadewale/davdeploy/actions/runs/45425670662)
and merged-main CI run
[45426759569](https://github.com/Bepoadewale/davdeploy/actions/runs/45426759569)
passed all seven checks. No ASG, EC2 instance, or control-plane resource was
created. AMI provenance, encrypted disks, scoped role, workload health,
update/recovery, teardown, full cost, and Nova execution remain unproven. See
`docs/tickets/ticket483.md`.

PR #485 merged as `13e34c4c29d72b72cee3b553176e1b93059e3244`; final-head CI
run [45449491450](https://github.com/Bepoadewale/davdeploy/actions/runs/45449491450)
and merged-main CI run
[45450437306](https://github.com/Bepoadewale/davdeploy/actions/runs/45450437306)
passed all seven checks. It records isolated direct Auto Scaling lifecycle evidence for the
bounded PR #483 profile. The no-egress test scaled from one `t3.micro` to two
and back, observed healthy ASG/EC2 status checks, then destroyed the test
stack. The group, launch template, and network are absent; both instance
records are terminated and local state is empty. This does not prove guest
application health, recovery, complete pricing, Nova dispatch, or
cross-account isolation. The merge added no AWS resources.

PR #486 merged as `ee3a407`; its final-head and merged-main checks passed and
the approved clean-room cleanup is complete. Its worktree and retained test
state/evidence remain preserved.

PR #487 merged as `426d81da901555b3fdabbde19d2c2d971319212d`; final-head run
[45476895398](https://github.com/Bepoadewale/davdeploy/actions/runs/45476895398)
and merged-main run
[45477538617](https://github.com/Bepoadewale/davdeploy/actions/runs/45477538617)
passed all seven checks. Its exact DynamoDB module test verified the bounded
configuration, restored a baseline while excluding a later write, and removed
both test tables. Local state is retained and empty; Nova dispatch is not
claimed. See `docs/test/test487.md`.

PR #488 reconciles the canonical status files through PR #487. PR #489 merged
as `5691f070400ac882c9291885668ba3d0150e48a2`; its final-head CI run
[45487279034](https://github.com/Bepoadewale/davdeploy/actions/runs/45487279034)
and merged-main run
[45488186730](https://github.com/Bepoadewale/davdeploy/actions/runs/45488186730)
passed all seven checks. Its exact `modules/lambda-service` test recorded a
reviewed create, synthetic v1 invocation, in-place v2 code update, monitored
teardown, and independent absence checks for the function, role, and log group.
Local state is retained and empty. See `docs/test/test489.md`; this is evidence
for the tested shape only and does not prove Nova dispatch.

Read-only recheck confirmed AWS account `654654474502`, no matching test
DynamoDB table, Auto Scaling group, EC2 instance, or PR #489 Lambda resources,
and zero active Terraform monitor operations (57 historical records). The
hosted control plane and its state/locks were not touched.

The plan-only runner, review, role trust verification, and tenant state APIs
are deployed, but no authenticated customer Nova request has produced a
recorded hosted plan. No Nova-dispatched customer workload is certified. The
owner accepts properly isolated direct same-account customer lifecycle tests
for the general lifecycle gate and exact tested resource shapes; this does not
verify Nova authorization or dispatch, or establish support for other shapes.
See [`docs/product/NOVA_CAPABILITY_EVIDENCE_MATRIX.md`](../product/NOVA_CAPABILITY_EVIDENCE_MATRIX.md)
for the detailed acceptance map.

PR #422's exact customer plan-role trust and bounded policy checks, PR #429's
provider-schema provenance, and PR #424's pricing are source-only. They do not
establish every effective AWS permission layer or Nova-dispatched execution.
Isolated customer-side lifecycle evidence is tracked separately by resource
shape and is accepted for the general lifecycle gate when its plan, observed
behaviors, teardown, and independent absence checks are recorded.

