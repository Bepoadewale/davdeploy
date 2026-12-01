# ticket622

PR: #622 — fix(nova): strengthen proposal graph repair guidance  
Branch: `fix/nova-graph-guidance-622`

## Problem / goal

The first post-v75 hosted plan-only attempt failed strict proposal validation with one sanitized `value_error` at `proposal`, after two generation attempts and one repair. The wrapper and resource shapes passed far enough to reach a root-level graph invariant. Strengthen the model's initial and repair guidance so it checks the complete declared resource graph before returning, while keeping typed validation and failure behavior strict.

## Current repo state

- Backend main `92946b76f2cb787d6e505d528fda8448a34a5ddc` is merged and deployed. Health is healthy; six Lambdas match the exact KMS-encrypted/versioned release object.
- PR #621 made the v75 prompt/tool wrapper guidance explicit and deployed it.
- Hosted run `e5043e61-91bd-4731-8cbc-a056f35891c6` failed before artifact creation: prompt `terraform-nova2-contract-v75`, 2 attempts/1 repair, 24,452 input / 5,645 output tokens, 33,437 ms, cost unavailable; one `value_error` at `proposal`.
- The same-content revision `e964317b-8a2c-44c0-a8d8-532d8ec3c9cf` is `SUBMITTED`, digest `0000592406b0c0ab957b4cce5ac893f2fbaa9831b0991a098ffa934054129505`, with no customer decision. No artifact, CodeBuild build, Terraform plan, customer approval, apply, or destroy exists for the failed attempt.

## Research / references used

- `apps/api/src/davdeploy/terraform_generation.py`: proposal graph validator feedback and initial/repair guidance.
- `apps/api/src/davdeploy/generated_deployment_contract.py`: strict graph invariants for unique IDs and addresses, declared dependencies/references/outputs, typed references, acyclic dependencies, and valid health/cost targets.
- `apps/api/src/davdeploy/model_gateway.py`: forced tool schema and description.
- Hosted evidence is limited to safe run metadata and the count `(value_error, proposal)`; raw Nova output was not accessed.

## Work planned for the PR

- [x] Add an explicit pre-return graph checklist to the shared initial and repair instructions.
- [x] Clarify that each reference must resolve against one declared resource ID and one declared output with the exact output type, while every dependency, health target/source, cost assumption, and secret-consumer binding must use declared IDs.
- [x] Include uniqueness and acyclic dependency checks; preserve the exact typed contract and trusted context.
- [x] Keep the same strict tool schema, validator, and fail-closed behavior; add focused regressions for the checklist.

## Acceptance criteria

- [x] Initial instructions and repair instructions include the same explicit graph consistency checks.
- [x] Tool schema, parser, and strict proposal validation are unchanged.
- [x] Focused tests and full repository verification pass.
- [x] Final-head PR CI run `46630771263` passed all seven jobs for `bad33d93f1795b19856b90b1e30fc0b5ffe1af60`; there are no review comments or unresolved feedback, and merge state is clean.
- [ ] After merge and exact-SHA deployment, one fresh same-digest, unapproved plan-only attempt is observed through a terminal safe state.
- [ ] If a valid artifact is produced, cost evidence, policy result, state boundary, exact saved-plan identity, and approval blockers are verified without approving it.

## Acceptance status

Implementation and local validation are complete. Final-head CI passed at `bad33d93f1795b19856b90b1e30fc0b5ffe1af60`; merge, deployment, and the post-deploy hosted gate remain open.

## Tests / validation performed

- Focused suite: `pytest -q tests/test_terraform_generation.py tests/test_queue_and_model_gateway.py tests/test_nova_plan_runs.py tests/test_customer_plan_review.py` — 238 passed.
- Full verification: `make VENV=/Users/adewale/Projects/davdeploy/.venv verify` — 2,235 passed; Ruff, Actions configuration, OpenAPI snapshot, and Compose configuration passed.
- Documentation conventions and final diff checks are pending.

## Evidence files produced

This ticket. No customer workload evidence file applies: the v75 run failed before artifact creation and did not reach customer Terraform execution.

## Boundaries

Do not access raw model output, raw Terraform plan/state, secrets, or signed URLs. Do not relax strict validation. Do not approve the customer plan or apply/destroy customer resources. No Nova calls until the focused code change is merged and deployed.

## Follow-up work

After CI and merge, deploy the exact SHA and make one fresh same-digest plan-only attempt. If it fails again, continue from safe diagnostics only; keep all approval and execution controls closed.
