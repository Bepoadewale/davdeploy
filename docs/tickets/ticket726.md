# ticket726 — let hosted Nova blueprint plans reach a saved plan

PR: https://github.com/Bepoadewale/davdeploy/pull/726
Branch: `fix/nova-plan-bundle-without-providers`

## Problem / goal

After #725, hosted run `c584af33` (revision `12a64ff2`) passed state bootstrap (credentials call HTTP 200). It then failed closed with `TERRAFORM_PLAN_REJECTED`.

The runner swallows the cause, so the plan was reproduced locally:
- exact staged build input `plans/nova-generated/builds/<build arn>/input.json`;
- verified staged Lambda artifact;
- Terraform 1.14.7 and AWS provider 5.100.0;
- a local HTTP state backend with the trusted scope digest;
- temporary STS credentials.

Three failures surfaced, one after another:
1. `aws_lambda_function.api_function.function_name is not a provider output`. The blueprint referenced a provider input.
2. The plan policy only accepted that reference form, while the ownership check also accepts a literal name plus `depends_on`. The literal form is the only one all three validators can agree on.
3. `Terraform execution workspace exceeds its size limit`. The bundle included `.terraform/providers`, and the pinned linux_amd64 AWS provider is 706,945,176 bytes, over the 512 MiB cap.

## Current repo state

- `main` at `b57f995`.

## Research / references used

- `generated_provider_validation` (reference rule).
- `generated_plan_ownership._untagged_relationship_is_bound`.
- `generated_plan_policy._owned_api_permission_function_binding`.
- `create_execution_workspace_bundle`.
- `nova_apply_codebuild` (`init -lockfile=readonly`).
- HashiCorp release listing for the provider size.

## Work planned for the PR

- **Blueprint:** the permission uses the function's literal name with `depends_on`, and the function no longer declares a `function_name` output.
- **Plan policy:** accepts a literal name bound to exactly one planned function it depends on. The reference form is unchanged.
- **Bundle:** leaves out `.terraform/providers`. The apply runner reinstalls providers with `init -lockfile=readonly`, which verifies the lockfile hashes.

## Acceptance criteria

- [x] Both blueprints validate against the pinned provider schema (checked locally against `terraform providers schema -json`).
- [x] The local reproduction with this branch returns a saved plan (`PLAN OK`).
- [x] Literal binding rejects another name and a missing dependency (new test).
- [x] The bundle leaves out providers, even when they are over the cap (new test).
- [ ] PR-head CI passes.
- [ ] Hosted rerun produces a saved plan (gate 2).

## Acceptance status

- Met: verified locally. Pending: CI and the hosted rerun.

## Tests / validation performed

- `pytest -q` — full suite passed. `make lint` (complexity baseline kept; helper extracted) and `pyright` — passed.

## Evidence files produced

- `docs/tickets/ticket726.md`

## Boundaries

The plan policy still returns DENY for this blueprint (11 findings) and pricing is `INCOMPLETE`. Those block exact-plan approval (gate 3) and are separate work.

## Follow-up work

- Resolve the blueprint's policy findings and pricing so its plan can be approved.
