# ticket736: wire the Nova exact-plan apply flags into the plan workflow

PR: https://github.com/Bepoadewale/davdeploy/pull/736
Branch: `feat/wire-nova-exact-plan-apply`

## Problem / goal

`enable_nova_exact_plan_apply_runner`, `enable_nova_exact_plan_apply_credential_broker`, `enable_nova_apply_role_onboarding` and `nova_apply_role_template_url` exist in the serverless control plane. The protected plan workflow never passed them, so the apply runner and broker could not be enabled. This is the follow-up from ticket735 / ADR-015.

## Current repo state

- `main` at `de0efd4` (after #735).
- The v3 apply-role template is published at `cloudformation/customer-nova-apply-role-dc3a3956….yaml` (the content hash was verified after upload).

## Research / references used

- `infrastructure/terraform/serverless-control-plane/variables.tf` (variable validations).
- `scripts/check_actions_configuration.py`.

## Work planned for the PR

- Pass the four variables from repository variables. Each defaults off or empty.
- Classify the new variable names in the Actions configuration allowlist.

## Acceptance criteria

- [x] `scripts/check_actions_configuration.py` passes.
- [ ] PR-head CI passes.
- [ ] With the variables set, the protected plan adds only the apply runner resources.

## Acceptance status

- Met locally.

## Tests / validation performed

- `scripts/check_actions_configuration.py`: passed.

## Evidence files produced

- `docs/tickets/ticket736.md`

## Boundaries

- The defaults stay off. Enabling apply is a repository-variable change, followed by a reviewed protected plan.

## Follow-up work

- Set the variables, then run the protected plan and apply.
- Create the customer apply-role stack.
