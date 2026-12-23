# ticket678 — Nova blueprint release candidate

PR: https://github.com/Bepoadewale/davdeploy/pull/678

Branch: `feat/nova-blueprint-rc-678`

## Problem / goal

Replace hosted Nova resource-by-resource Terraform authoring with bounded blueprint selection and deterministic resource wiring. Preserve the existing tenant isolation, source binding, pricing, plan policy, saved-plan approval, and protected execution boundaries. Batch known wiring regressions in GitHub CI before the next hosted request.

## Current repo state

- The candidate worktree is based on current `origin/main` `1da88fe8ecaf5dbc899a3d3a0b139d99160cbf74` (merged dependency update #688). That commit is an ancestor of the candidate branch.
- PR #678 is open and ready for review. Full run `51001629981` on `c77edae1` failed the complexity ratchet; full run `51338975558` on `c050f4b7` confirms that the complexity and type/lint checks now pass and all infrastructure checks pass. Its Python and local-e2e jobs each found two test failures: a Lambda source-artifact fixture removed resources still referenced by its cost assumptions, and the newly added canary workflow used tag-pinned actions. The current worktree retains the base resources in that fixture, pins both canary actions to immutable SHAs, and addresses the second P1 policy review finding about matching the planned literal Lambda function name to the exact typed resource reference. Replacement full CI is required.
- Latest recorded hosted Nova run is v115 (`proposal_invalid` before a valid proposal or plan). Latest recorded protected control-plane plan is `47509006190` (Lambda read denial); neither is evidence for this candidate.
- A fresh read-only AWS CLI preflight now passes for the expected account, the API and worker Lambdas, Nova 2 Lite availability, plan and release S3 buckets, and their configured KMS keys. This replaces the older owner-reported restriction as the current CLI evidence. The official GitHub canary has not run; its workflow requires `main`, so it follows merge and merged-main CI.
- The furthest hosted workload gate remains **0/6**: valid proposal, saved plan, exact-plan approval, protected apply, health check, lifecycle observed.
- PR #519 (ECS Express renderer) remains a separate open draft with a merge conflict. The first planned workload is API + relational data + storage + asynchronous jobs, so #519 is not required for this candidate and remains parked.

## Research / references used

- `apps/api/src/davdeploy/terraform_generation.py` and `nova_blueprint_selection.py` — hosted model-generation boundary and typed selection.
- `apps/api/src/davdeploy/nova_blueprints.py`, `generated_deployment_contract.py`, `generated_plan_policy.py`, and `nova_plan_access.py` — deterministic graph, strict proposal, policy, and fixed customer plan permissions.
- `apps/api/src/davdeploy/nova_source_artifact.py`, `generated_terraform_plan.py`, `generated_plan_artifacts.py`, `nova_apply_contract.py`, and `nova_apply_workspace.py` — artifact provenance and exact workspace integrity.
- `apps/api/src/davdeploy/nova_apply_access.py` — current exact-plan apply profile and AWS session-policy size bound.
- `scripts/validate_nova_blueprints.py` and `.github/workflows/nova-draft-contracts.yml` — candidate fixtures, provider-schema validation, Terraform validation, and CI execution.
- `docs/product/COMPOSED_EXECUTION_GOAL.md` and `/Users/adewale/Projects/DAVDEPLOY_NOVA_SESSION_PROMPT.md` — synthetic workload and acceptance boundary.
- [AWS Aurora Data API availability and version constraints](https://docs.aws.amazon.com/AmazonRDS/latest/AuroraUserGuide/data-api.regions.html).
- [AWS Aurora pricing](https://aws.amazon.com/rds/aurora/pricing/).
- [AWS IAM `DescribeLogGroups` authorization](https://docs.aws.amazon.com/AmazonCloudWatchLogs/latest/APIReference/API_DescribeLogGroups.html).

## Implementation constraint discovered

- The first synthetic workload explicitly requires relational reads/writes, private file storage, jobs, and `backup_recovery`. The DynamoDB blueprint alone cannot satisfy it. The relational blueprint uses private Aurora PostgreSQL with the Data API; service availability and engine constraints are documented by [AWS](https://docs.aws.amazon.com/AmazonRDS/latest/AuroraUserGuide/data-api.regions.html).
- The request names backup recovery but supplies no numeric recovery-point or recovery-time objectives. The candidate carries typed objectives and fails closed when they are absent; fixture values are labelled synthetic and are not customer commitments. A configured backup is not proof of restore behavior.
- The original recorded `Bepoadewale/fitness-backend` commit `319008b2a4f2a62d0cff34e57194725a37a3f3b5` has a Flask `app.py`, no required root `index.py` Lambda entrypoint, and in-memory data. It does not implement the requested relational, storage, and queue behavior. A compatible pinned source revision and successful artifact build are required before the real hosted request.
- The candidate now resolves an immutable source artifact from a successful tenant/project/revision-scoped build record, verifies its receipt/version/bytes and entrypoint, stages those exact bytes under the CodeBuild build ARN, and binds source identity into manifest v23. Apply contract/workspace checks verify the same artifact digest. Entrypoint validation is a packaging check, not runtime compatibility evidence.
- The failed CI run caught a Terraform-invalid `aws_lambda_function.api_function.name` traversal and an access-scope mismatch for the Lambda permission. The blueprint now binds the permission to the provider's `function_name` attribute, and policy validation proves that exact Lambda binding before allowing an API Gateway source ARN to remain unknown in the plan.
- The latest automated review found that the ownership validator rejected the exact generated `aws_lambda_function.api_function.function_name` reference before the plan could run. The current worktree accepts only the exact same-plan function expression with its matching dependency and adds a negative check for an unknown parent.
- A second P1 review finding identified a representation mismatch in the API permission policy proof: the proposal contains a typed Lambda reference, trusted configuration contains its Terraform interpolation, and the saved plan contains the known literal function name. The current worktree validates those three values against the same declared Lambda resource and adds positive and negative regression coverage. This finding must be included in the next full CI run and the review thread resolved only after that evidence passes.
- Full run `51001629981` passed Pyright and Ruff. Its complexity ratchet then failed because `_persist_verified_nova_plan_result`, `_prepare_generated_plan_run`, `generated_plan_manifest`, `run_nova_plan_build`, and `validate_nova_apply_request` grew beyond their recorded baselines, and `_validate_input_document` exceeded the per-function limit. The local-e2e demos and customer-plan E2E passed before `make verify` stopped at the same complexity gate; the Python and local-e2e test suites were not reached.
- Full run `51338975558` passed complexity, Ruff, Pyright, docs conventions, policy, secrets, supply-chain, Terraform security, and cloud-contracts. The Python suite ran 2,561 tests: 2,559 passed and the two test assertions above failed. Local-e2e completed its smoke checks, demos, customer-plan persistence path, and trace check, then failed at `make verify` on the same two tests. The full test outcome is therefore not yet green.
- Full run `51342339446` on `0e85ec04` passed complexity, Ruff, Pyright, docs, policy, secrets, supply-chain, Terraform security, and cloud-contracts. Python ran 2,562 tests: 2,560 passed and two policy regression fixtures failed. The new fixture omitted Terraform's significant address prefix from a reference traversal; an existing blueprint fixture represented the permission's planned Lambda name as an HCL expression rather than its known planned string. The current worktree corrects both fixtures. Local-e2e passed smoke, demo, customer-plan, persistence, and trace checks, then failed at `make verify` on those same tests.
- The workload acceptance requires an authenticated API call. The original blueprint's `$default` route used `NONE`, which did not satisfy that requirement. The current worktree sets the route to `AWS_IAM` and asserts that mode in the blueprint test; this preserves authenticated invocation without adding a separate identity-provider resource.
- The CI feedback also caught a stale fake plan-runner interface and stale expectations after diagnostics became batched and the status payload gained source provenance. The fixtures now match the production call contract; the plan-history expectation includes the added provenance summary.
- The exact-plan apply profile currently supports S3, SQS, and DynamoDB. It does not support this blueprint's Lambda, API Gateway, IAM, Aurora, and VPC resources. A reviewed least-privilege profile for the actual saved plan remains necessary before any customer apply; the role-policy size must remain within AWS STS's 2,048-byte limit.
- The PR adds a bounded Aurora Data API cost path. Current catalog evidence and actual usage assumptions must be present on a hosted saved plan before approval.

## Work planned for the PR

- Wire hosted plan preparation to ask Nova only for a typed blueprint choice, sizing parameters, and rationale; trusted code compiles the resource graph and references.
- Provide deterministic NoSQL and relational serverless API/storage/queue blueprints. Preserve required capabilities and typed recovery objectives in the proposal.
- Bind Lambda ZIP bytes to the immutable customer build record through plan staging, saved-plan manifest, approval workspace, and apply verification.
- Add eight named representative blueprint cases covering prior wiring classes, both data paths, private relational networking, and typed recovery. CI runs schema, ownership, plan-access, and pinned Terraform validation.
- Keep the existing bounded multi-finding feedback, canary guard, one-plan-per-commit guard, and RC workflow.
- Require AWS_IAM authentication on the workload API route so the acceptance's write/read check is authenticated.

## Acceptance criteria

- [ ] Hosted preparation uses blueprint selection and deterministic compilation; final-head GitHub CI passes.
- [ ] The relational graph passes typed proposal, provider schema, ownership, plan-access, and Terraform validation in GitHub CI.
- [ ] The customer API route requires AWS_IAM authentication for health and application requests.
- [ ] The exact Lambda source bytes are bound to the approved revision and included in the saved-plan/apply workspace contract; final-head GitHub CI passes.
- [ ] All eight representative fixture cases pass in GitHub CI.
- [x] Up to eight independent plan-access findings are collected into one sanitized repair response; strict final validation remains in force.
- [x] A read-only same-commit environment canary is required before a protected plan, and a candidate commit is limited to one protected plan attempt.
- [x] The RC process batches related changes and keeps one evidence log; no customer approval, apply, or destroy was performed.
- [ ] Full PR checks pass on the final candidate head; complexity and ownership fixes are in progress and need a replacement run.
- [ ] Merged-main CI passes.
- [ ] Official same-main-commit hosted environment canary passes.
- [ ] One protected control-plane plan and one hosted plan request reach a new workload gate.

## Acceptance status

- [ ] Candidate implementation and both P1 review fixes are complete and committed on the PR branch.
- [ ] Replacement full PR CI passes on the final candidate head.
- [ ] Merged-main CI and the official read-only AWS canary pass.
- [ ] Hosted proposal and saved-plan gates are proven for the selected workload.
- [ ] Approval/apply and lifecycle gates remain unproven and are not authorized by this PR.

## Tests / validation performed

- See [`docs/test/test678.md`](../test/test678.md), the single RC evidence log.
- No local test suite is run for the active Nova workload goal.
- CI run `50920685521` failed on the prior ready head; full-matrix run `50925235217` found documentation, typing, and import-order issues. Run `51001629981` passed Pyright/Ruff and infrastructure checks but failed complexity ratcheting before the test suites. Run `51338975558` passed complexity, Pyright/Ruff, and all infrastructure checks; 2,559 tests passed and two tests failed due to a stale cost-assumption fixture and unpinned workflow actions. Run `51342339446` passed all non-test checks and 2,560 tests, with two policy regression fixtures failing. The current worktree corrects those fixture models, makes the API route require AWS_IAM, and retains the exact Lambda identity policy fix. No local test suite is run for this goal.

## Evidence files produced

- `docs/tickets/ticket678.md`
- `docs/test/test678.md` — single RC evidence log.
- Private ledger: `/Users/adewale/Projects/DAVDEPLOY_NOVA_GOAL_STATUS.md`.

## Boundaries

No customer proposal, plan, approval, apply, destroy, or AWS mutation has been performed by this candidate. A successful official canary permits the next protected control-plane plan; it does not authorize applying a customer plan. Customer apply remains behind a reviewed, exact-plan profile and an explicit approval bound to the saved manifest.

## Follow-up work

After candidate CI and merge: run merged-main CI, execute the official read-only canary against that exact `main` SHA, then make one protected control-plane plan attempt. Before one hosted request, prepare a compatible source revision and typed recovery targets, complete read-only configuration checks, and ensure the plan/apply access profile is reviewed. Record only the furthest verified workload gate. Keep #519 parked unless the selected workload requires ECS Express.
