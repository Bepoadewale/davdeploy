# ticket622

PR: #622 — fix(nova): strengthen proposal graph repair guidance  
Branch: `fix/nova-graph-guidance-622`

## Problem / goal

The first post-v75 hosted plan-only attempt failed strict proposal validation with one sanitized `value_error` at `proposal`, after two generation attempts and one repair. The wrapper and resource shapes passed far enough to reach a root-level graph invariant. Strengthen the model's initial and repair guidance so it checks the complete declared resource graph before returning, while keeping typed validation and failure behavior strict.

## Current repo and hosted state

- Backend main `92946b76f2cb787d6e505d528fda8448a34a5ddc` is merged and deployed. Health is healthy; six Lambdas match the exact KMS-encrypted/versioned release object.
- PR #621 made the v75 prompt/tool wrapper guidance explicit and deployed it.
- Hosted run `e5043e61-91bd-4731-8cbc-a056f35891c6` failed before artifact creation: prompt `terraform-nova2-contract-v75`, 2 attempts/1 repair, 24,452 input / 5,645 output tokens, 33,437 ms, cost unavailable; one `value_error` at `proposal`.
- The same-content revision `e964317b-8a2c-44c0-a8d8-532d8ec3c9cf` is `SUBMITTED`, digest `0000592406b0c0ab957b4cce5ac893f2fbaa9831b0991a098ffa934054129505`, with no customer decision. No artifact, CodeBuild build, Terraform plan, customer approval, apply, or destroy exists for the failed attempt.

## Research / references

- `apps/api/src/davdeploy/terraform_generation.py`: proposal graph validator feedback and initial/repair guidance.
- `apps/api/src/davdeploy/generated_deployment_contract.py`: strict graph invariants for unique IDs and addresses, declared dependencies/references/outputs, typed references, acyclic dependencies, and valid health/cost targets.
- `apps/api/src/davdeploy/model_gateway.py`: forced tool schema and description.
- Hosted evidence is limited to safe run metadata and the count `(value_error, proposal)`; raw Nova output was not accessed.

## Work planned

- Add an explicit pre-return graph checklist to the initial proposal instructions and repair instructions.
- Clarify that each reference must resolve against one declared resource ID and one declared output with the exact output type, while every dependency, health target/source, cost assumption, and secret-consumer binding must use declared IDs.
- Include uniqueness and acyclic dependency checks; preserve the exact typed contract and trusted context.
- Keep the same strict validator and fail-closed behavior; add focused regressions for the checklist.

## Acceptance criteria

- [ ] Initial instructions and repair instructions include the same explicit graph consistency checks.
- [ ] Tool schema, parser, and strict proposal validation are unchanged.
- [ ] Focused tests and full repository verification pass.
- [ ] PR CI and review are clean; ticket is current before merge.
- [ ] After merge and exact-SHA deployment, one fresh same-digest, unapproved plan-only attempt is observed through a terminal safe state.
- [ ] If a valid artifact is produced, cost evidence, policy result, state boundary, exact saved-plan identity, and approval blockers are verified without approving it.

## Validation performed

Bootstrap only so far. No implementation, test, or hosted retry has been performed for PR #622.

## Evidence files

This ticket. No customer workload evidence file applies: the v75 run failed before artifact creation and did not reach customer Terraform execution.

## Boundaries

Do not access raw model output, raw Terraform plan/state, secrets, or signed URLs. Do not relax strict validation. Do not approve the customer plan or apply/destroy customer resources. No Nova calls until the focused code change is merged and deployed.

## Follow-up

Resume at PR #622 implementation and validation. If the post-deploy run fails again, make the next change from safe diagnostics only; keep all approval and execution controls closed.
