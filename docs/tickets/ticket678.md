# ticket678 — Nova blueprint release candidate

PR: https://github.com/Bepoadewale/davdeploy/pull/678
Branch: `feat/nova-blueprint-rc-678`

## Problem / goal

Nova currently authors Terraform resource graphs directly. Independent wiring mistakes consume multiple model retries, hosted runs, and PRs. Replace resource-by-resource authoring on the hosted customer-plan path with a bounded blueprint choice and typed parameters, then compile the chosen blueprint deterministically. Batch historical failure cases in CI and keep approval, cost, policy, tenant, and apply controls unchanged.

## Current repo state

- `origin/main` is `7a18e5621b44303d5e26987937f4102f00a269e7` (PR #702), merged into this branch on 2026-12-10.
- The latest hosted Nova attempt is v115 and failed `proposal_invalid` before a proposal artifact or customer plan was produced.
- The latest protected control-plane Terraform plan is run `47509006190`; it failed on Lambda reads. Owner reports AWS Support disabled Lambda, Bedrock, and other services pending an open case. No further protected plan or Bedrock invocation is authorized until a read-only environment canary succeeds.
- `NovaTerraformGenerator.generate` asks the model for individual `resources[*]` and current plan-access validation feedback is singular.

## Research / references used

- `apps/api/src/davdeploy/terraform_generation.py` — current resource-level schema, retries, sanitization, and repair feedback.
- `apps/api/src/davdeploy/generated_deployment_contract.py` — typed proposal, resource graph, secret and health constraints.
- `apps/api/src/davdeploy/nova_plan_access.py` — fixed plan permission profile and resource scoping.
- `apps/api/src/davdeploy/generated_plan_policy.py` — the exact-plan policy requires a source-bound Lambda ZIP path, hash, and complete known configuration; these must remain bound when a blueprint renders the graph.
- `apps/api/src/davdeploy/cloud_execution.py` — the registered CodeBuild renderer selects one module instance per run. A blueprint cannot assume that several existing module roots can be composed into one saved plan without extending this contract.
- `docs/product/COMPOSED_EXECUTION_GOAL.md` and `/Users/adewale/Projects/DAVDEPLOY_NOVA_SESSION_PROMPT.md` — first workload requirements and acceptance boundary.
- Owner's 2026-12-05 release-candidate advice in conversation.

## Implementation constraint discovered

The existing synthetic customer request explicitly requires relational database writes and reads
(recorded in the private goal status ledger on 2026-11-29); the current DynamoDB
blueprint does not satisfy that requirement. It must not be substituted for that request. The first
customer gate still needs a vetted relational blueprint, including its network, database, secret,
cost, recovery and application bindings, before the selector can be enabled for that workload.
The current VPC policy requires a NAT-based topology whose gateway and route resources the
Nova plan-access profile does not allow, and the Lambda policy rejects VPC attachment. An
isolated database VPC and Aurora Data API could avoid NAT and Lambda VPC attachment, but that
path still needs explicit policy, pricing, IAM and application-contract validation. AWS documents
[Data API availability and version constraints](https://docs.aws.amazon.com/AmazonRDS/latest/AuroraUserGuide/data-api.regions.html).
The draft extends Aurora pricing to bound Data API request and payload units, Secrets Manager,
and up to 31 days of Aurora capacity. It uses explicit customer usage assumptions and current
regional price catalog data; [AWS describes these charges](https://aws.amazon.com/rds/aurora/pricing/).
The new pricing path still requires CI and live catalog verification before approval.
The blueprint now declares a bounded-retention CloudWatch log group and proves it belongs to
the same Lambda. The plan profile adds no CloudWatch read access, so an existing log group
requiring refresh remains unsupported. Apply permission still needs a reviewed extension;
CloudWatch's [`DescribeLogGroups` restrictions](https://docs.aws.amazon.com/AmazonCloudWatchLogs/latest/APIReference/API_DescribeLogGroups.html)
need particular care because tag conditions cannot scope that read.
The existing exact-plan apply profile covers S3, SQS and DynamoDB only. It does not yet authorize
the blueprint's Lambda, API Gateway, IAM, Aurora or VPC changes; those resources require a separately
scoped apply profile and tests before any customer workload can be deployed.
The composed relational proposal originally produced a 2,712-byte plan-role session policy,
exceeding AWS Security Token Service's 2,048-byte inline policy limit. The draft now attempts a
more compact equivalent with an unconditional explicit deny outside exact resource ARNs and a
separate regional deny for network metadata. CI and a live identity-policy check must verify the
size and effective permissions; raising the local limit cannot solve this AWS restriction.
The pinned AWS provider exposes `publicly_accessible` on Aurora instances, not the cluster;
the draft adds a narrow check for newly created clusters that verifies the planned instances
are private instead of requiring a nonexistent cluster field. Existing clusters remain fail-closed.

The blueprint compiler must feed the existing generated-proposal, source-bound Lambda artifact, cost, policy, saved-plan, and approval pipeline. The separate module CodeBuild path currently dispatches one module instance per run, so using it as if it already produced one composed reviewable plan would skip or weaken the required hosted plan gate. The blueprint work must either render a full typed graph into the current generated-plan path or make a reviewed extension to the plan-input contract before changing dispatch.

The generated-plan worker has a further artifact gap. `GeneratedTerraformPlanRunner`
now supports staging a supplied ZIP and preserving it in the workspace bundle, but the
hosted worker has no trusted artifact producer or input binding connected to that path.
The Lambda policy checks a known filename and a SHA-256-shaped value, but
those checks alone do not bind the bytes to an approved source commit or make the bytes
available for exact apply. The separate customer executor has a source-commit and artifact
flow; that does not automatically provide the generated-plan worker with its artifact.
The blueprint path must add and verify an explicit immutable source-artifact contract,
stage and hash the exact bytes in the private workspace, include them in the approved
workspace artifact, and verify the binding before plan and apply. Do not fabricate a ZIP,
accept a model-supplied hash as evidence, or relax the exact-plan boundary.

The recorded customer repository is `Bepoadewale/fitness-backend`, with previously
recorded commit `319008b2a4f2a62d0cff34e57194725a37a3f3b5`. A read-only
inspection of that commit found a Flask `app.py`, not the `index.handler` entrypoint
required by this blueprint and its existing ZIP builder. Its inspected application
uses an in-memory user dictionary and does not implement the requested storage,
relational data and queue behavior. A matching application and independently
verified source commit are still required; infrastructure alone cannot create that
behavior. The artifact reader now rejects a ZIP without one bounded, syntactically
valid `index.py` defining a top-level `handler`. This is only a packaging check,
not proof of runtime behavior or compatibility with the requested operations.
The original submitted request also names `backup_recovery`; the blueprint currently
rejects that capability rather than silently dropping it. Seven-day database backups
and bucket versioning alone do not prove its requested recovery requirements. The
capability and its actual recovery objectives need a typed, verified mapping and
recovery evidence before this request can pass the blueprint gate.

## Work planned for the PR

- Add vetted serverless API/data/async blueprint definitions. Nova chooses a blueprint and fills bounded typed workload parameters and rationale; trusted code renders all resource references, IAM wiring, secret locations, and security settings.
- Route the hosted customer-plan generation path through blueprint selection and the existing strict proposal, pricing, policy, and saved-plan pipeline.
- Add 5–10 representative replay fixtures, including historical hosted failures, and run deterministic blueprint compilation, typed validation, plan-access validation, and `terraform validate` in GitHub CI. Add a separate opt-in live Nova benchmark for after AWS service access returns; do not invoke Bedrock while the account restriction is active.
- Return all independent allowlisted validator findings in one bounded feedback set per model attempt, within the existing five-attempt and time limits.
- Add an environment canary for Lambda, Bedrock model availability, S3, and KMS reads; require a successful same-commit canary before a protected Terraform plan.
- Document the release-candidate loop: batch findings, keep one RC evidence log, do not issue a PR for an isolated finding, stop after three PRs without a new hosted gate, and track the furthest hosted workload gate.

## Acceptance criteria

- [ ] Hosted generation asks Nova for a blueprint and typed parameters, not Terraform resource-by-resource wiring.
- [ ] Blueprint compiler produces a complete, deterministic graph for the first synthetic API/storage/database/async workload; all security wiring is trusted code.
- [ ] The Lambda artifact is bound to the approved source revision, securely staged and hashed,
  included in the reviewed execution workspace, and verified again at apply.
- [ ] At least five representative fixture scenarios, including prior failure classes, pass the deterministic validator and Terraform validation in CI.
- [x] Up to eight independent plan-access findings are collected and returned in one sanitized feedback set; final schema/security validation remains strict.
- [x] Read-only environment canary reports fixed safe service statuses; at most one protected control-plane plan can start per commit, and it requires a successful canary for that same commit.
- [x] Release-candidate instructions and one evidence log replace per-finding PR churn; draft PRs skip the full CI matrix until the candidate is ready.
- [x] No customer approval, workload execution, apply, or destroy has been performed in this PR.

## Acceptance status

- [ ] Implementation complete.
- [ ] PR-head GitHub CI passes on the final candidate commit.
- [ ] Merged-main CI passes.
- [ ] Protected plan is deferred until AWS Support restores the account services and the same-commit canary passes.

## Tests / validation performed

- No local test suites will be run. GitHub CI is the validation path.
- `git diff --check` — pending for the complete RC.
- GitHub CI and generated Terraform validation — pending implementation.
- The draft PR's GitHub checks were skipped, not passed; complete CI is required once the RC is ready.
- The canary has not been run; AWS services remain restricted per owner report.
- Source code adds bounded Lambda ZIP staging, proposal digest comparison and workspace bundle
  preservation, with GitHub CI regression cases. This does not establish source provenance:
  the trusted artifact build, tenant/revision association and worker input are not connected yet.
- Added a deterministic API, private storage, DynamoDB and queue blueprint and five sizing
  scenarios. Draft CI validated the provider schema and Terraform configuration; the blueprint
  remains unconnected to hosted generation. Exact-plan policy compatibility, historical failure
  replay and customer-source provenance still need verification. In particular, API Gateway's
  generated invocation source is unknown before apply; policy now accepts it only when the
  trusted configuration and saved plan prove the exact same-plan API binding. The SQS consumer
  policy can verify a literal role ARN against the same planned role. These targeted checks do
  not yet prove the full composed plan is eligible for review.
- Source code includes an immutable-version artifact reader with scope, receipt, size and byte
  checks. It is not wired to a separately authenticated build job or the hosted worker; its
  binding must come from a verified durable tenant-scoped build record, never model output.

## Evidence files produced

- `docs/tickets/ticket678.md`
- `docs/test/test678.md` — the single RC evidence log; no customer workload has been run.
- Private ledger: `/Users/adewale/Projects/DAVDEPLOY_NOVA_GOAL_STATUS.md`

## Boundaries

No credentials, customer data, AWS resource mutations, approval decisions, apply, or destroy. Blueprint output remains untrusted until typed validation, exact policy/cost evaluation, saved-plan review, and customer approval. The existing protected apply boundary is unchanged.

## Follow-up work

After AWS Support restores Lambda, Bedrock, and related service access, run the read-only environment canary, one protected plan for the RC, then one hosted blueprint workload request. Continue from its furthest newly achieved acceptance gate.
