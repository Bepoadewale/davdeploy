# test678 — Nova blueprint release candidate evidence

Date: 2026-12-21

Execution type: repository review, GitHub metadata, and read-only AWS CLI preflight

Customer workload gate: 0/6

Customer repository: `Bepoadewale/fitness-backend` (read-only compatibility inspection)

Commit: `319008b2a4f2a62d0cff34e57194725a37a3f3b5` (customer source; current candidate head is listed below)

AWS account: expected protected-plan account; caller matched the configured account

AWS region: `us-east-1`

## Candidate identity

- Repository: `Bepoadewale/davdeploy`
- Local branch: `feat/nova-blueprint-rc-678`
- Current local base: `origin/main` `1da88fe8ecaf5dbc899a3d3a0b139d99160cbf74`, confirmed as an ancestor of this branch.
- Local candidate HEAD before this evidence update: `2fd646ff5b322c88fc6c9f6d1f590be563eb0a14`.
- PR #678 remains open and draft. Its remote head is `66387c61142af8f215ff84603beb7acb67587d15`; the current local code and this evidence have not yet been pushed.

## Commands executed

- `git fetch origin main` — passed; fetched the current remote `main`.
- `git merge-base --is-ancestor origin/main HEAD` — passed; the candidate contains current `main`.
- `git diff --check` — passed for the current worktree.
- `gh pr view 678` — confirmed open, draft, base `main`, clean merge state; remote head is older than the local candidate.
- `gh pr checks 678` — latest draft-contract job, run [49156787894](https://github.com/Bepoadewale/davdeploy/actions/runs/49156787894), passed on the old remote head. The full-matrix jobs were skipped because the PR is draft; this does not validate current worktree changes.
- No local test suite was run, following the active Nova-goal instruction. The fixture suite, provider-schema checks, Terraform validation, lint, and all required checks must run on the final GitHub candidate head.

## Observed result

All checks used the existing AWS CLI identity and `us-east-1`; no deployment, resource mutation, direct Nova invocation, or customer request was made.

- `aws sts get-caller-identity` — passed; caller account matches the configured protected-plan account.
- `aws lambda get-function-configuration --function-name davdeploy-api` and `...davdeploy-worker` — both `Active`, last update `Successful`.
- `aws bedrock get-foundation-model-availability --model-id amazon.nova-2-lite-v1:0` — authorization, entitlement, region, and agreement all `AVAILABLE`/`AUTHORIZED`.
- `aws s3api head-bucket` for the configured Terraform plan and release buckets — both passed in the configured region.
- `aws kms describe-key` for the configured plan and release key ARNs — both `Enabled`.
- The official GitHub hosted-environment canary has not run. The workflow is main-only and is not yet present on the current default branch; it must run against the exact merged candidate commit before a protected plan or hosted request.

## Code and artifact evidence

- Hosted plan preparation now calls the bounded blueprint selector and compiles deterministic resource wiring. The chosen relational path uses a private Aurora PostgreSQL cluster and the Data API; it does not imply customer application compatibility.
- Typed recovery objectives are preserved in the proposal. The hosted path fails closed when `backup_recovery` is present without explicit typed RPO/RTO values.
- Source ZIP resolution requires a successful tenant/project/revision-scoped artifact build, checks its immutable receipt/version/hash/size and `index.handler` packaging contract, stages the bytes under the exact CodeBuild build prefix, and includes source identity in manifest v23 and the apply workspace check.
- Eight named fixture cases are configured for the candidate CI workflow. A loop-unpacking defect found during review was corrected before final CI. No current-head fixture result exists yet.
- `Bepoadewale/fitness-backend` at previously recorded commit `319008b2a4f2a62d0cff34e57194725a37a3f3b5` remains incompatible: Flask `app.py`, no root `index.py`, in-memory data, and no required relational/storage/queue behavior. A compatible pinned customer source revision and artifact build are still required.
- The current exact-plan apply profile does not authorize all resources in the selected blueprint. Customer apply is therefore not ready; no permission expansion or customer plan approval has occurred.

## Not run / unverified

- Full GitHub PR checks on the current candidate head: pending.
- Merged-main CI and the official same-commit GitHub AWS canary: pending.
- Protected control-plane plan for this candidate: not run.
- Hosted Nova proposal or saved customer plan: not run.
- Exact-plan customer approval, protected customer apply, health check, recovery/restore, lifecycle observation, and teardown: not run.
- Runtime behavior of the customer application and actual observed recovery objectives: unverified.

## Teardown

No AWS resource was created, so no teardown was required. No Terraform state, customer approval, workload, or customer data was changed. The CLI preflight was read-only. A successful environment canary is only a prerequisite for one protected control-plane plan; it is not customer-plan approval.

## Final boundary

No customer proposal, saved plan, approval, apply, health check, recovery/restore, lifecycle observation, or teardown is claimed. No customer action is authorized by this evidence.
