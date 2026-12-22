# test678 — Nova blueprint release candidate evidence

Date: 2026-12-22

Execution type: repository implementation, GitHub CI evidence, and read-only AWS CLI preflight

Customer workload gate: 0/6

Customer repository: `Bepoadewale/fitness-backend` (read-only compatibility inspection)

Commit: `319008b2a4f2a62d0cff34e57194725a37a3f3b5` (customer source; candidate implementation commit is listed below)

AWS account: expected protected-plan account; caller matched the configured account

AWS region: `us-east-1`

## Candidate identity

- Repository: `Bepoadewale/davdeploy`
- Local branch: `feat/nova-blueprint-rc-678`
- Current local base: `origin/main` `1da88fe8ecaf5dbc899a3d3a0b139d99160cbf74`, confirmed as an ancestor of this branch.
- The source implementation is in commits `c7dcbc53` and `6448b9b9`; CI-fix commit `c77edae1` was the head for run `51001629981`.
- PR #678 is open and ready for review. This follow-up addresses the latest complexity failures and ownership review finding; its replacement full CI run is pending.

## Resources created

None. The GitHub CI run and AWS preflight created no AWS resources.

## Commands executed

- `git fetch origin main` — passed; fetched the current remote `main`.
- `git merge-base --is-ancestor origin/main HEAD` — passed; the candidate contains current `main`.
- `git diff --check` — passed for the current worktree.
- `gh pr view 678` — confirmed open, ready for review, base `main`, clean merge state.
- `gh pr checks 678` — contract run [50920685521](https://github.com/Bepoadewale/davdeploy/actions/runs/50920685521) failed on head `68f27ce0`; full-matrix run [50920689604](https://github.com/Bepoadewale/davdeploy/actions/runs/50920689604) was skipped after the draft-to-ready transition did not trigger the full workflow. The old draft-contract run [49156787894](https://github.com/Bepoadewale/davdeploy/actions/runs/49156787894) passed only on an older head.
- Full PR run [50925235217](https://github.com/Bepoadewale/davdeploy/actions/runs/50925235217) on candidate head `6448b9b9` completed with `cloud-contracts`, `policy`, `secrets`, `supply-chain`, and `terraform-security` passing. `docs-conventions` failed because this evidence file lacked `## Resources created`; `python` found eight Pyright optional-member errors in Aurora pricing evidence; `local-e2e` stopped at Ruff import ordering before tests ran. This pushed follow-up adds the missing evidence section, explicit optional-value guards, and sorted imports.
- Full PR run [51001629981](https://github.com/Bepoadewale/davdeploy/actions/runs/51001629981) on `c77edae1` passed docs, policy, secrets, supply-chain, Terraform security, and cloud-contracts. Pyright and Ruff passed, but both Python and local-e2e failed the complexity ratchet: six existing functions grew beyond their baselines and `_validate_input_document` exceeded the limit. Local-e2e's earlier demos and customer-plan E2E passed; the suite stopped before `make test`. Automated review also found that the generated Lambda permission's exact function reference was not accepted by the ownership check. The current worktree splits the affected validation/generation code into helpers and adds exact-reference ownership validation with a regression case.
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
- Eight named fixture cases are configured for the candidate CI workflow. A loop-unpacking defect found during review was corrected before final CI. Cloud-contracts passed on `51001629981`; Python/local-e2e still need a full run after the complexity and ownership fixes.
- The failed contract run found 18 failures (including parameterized cases): Lambda attribute references rendered as unsupported `.name`, plan-access validation rejected the exact API permission binding, the CodeBuild fake did not accept the new staged-source-artifact argument, and several older fixture expectations did not include the current prompt/status/manifest contracts. The Terraform validation job independently confirmed `.name` is not a provider attribute. The candidate now uses the provider's `function_name` output, proves the exact API-to-Lambda binding, and updates the fake interface and fixtures. A second full CI run found the documentation, optional-typing, and import-order issues recorded above; replacement full CI is pending on this follow-up.
- `Bepoadewale/fitness-backend` at previously recorded commit `319008b2a4f2a62d0cff34e57194725a37a3f3b5` remains incompatible: Flask `app.py`, no root `index.py`, in-memory data, and no required relational/storage/queue behavior. A compatible pinned customer source revision and artifact build are still required.
- The current exact-plan apply profile does not authorize all resources in the selected blueprint. Customer apply is therefore not ready; no permission expansion or customer plan approval has occurred.

## Not run / unverified

- Replacement full GitHub PR checks after the complexity and ownership fixes: pending.
- Merged-main CI and the official same-commit GitHub AWS canary: pending.
- Protected control-plane plan for this candidate: not run.
- Hosted Nova proposal or saved customer plan: not run.
- Exact-plan customer approval, protected customer apply, health check, recovery/restore, lifecycle observation, and teardown: not run.
- Runtime behavior of the customer application and actual observed recovery objectives: unverified.

## Teardown

No AWS resource was created, so no teardown was required. No Terraform state, customer approval, workload, or customer data was changed. The CLI preflight was read-only. A successful environment canary is only a prerequisite for one protected control-plane plan; it is not customer-plan approval.

## Final boundary

No customer proposal, saved plan, approval, apply, health check, recovery/restore, lifecycle observation, or teardown is claimed. No customer action is authorized by this evidence.
