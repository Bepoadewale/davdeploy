# Nova proposal boundary follow-up

PR: pending
Branch: `fix/nova-proposal-boundary-615`

## Problem / goal

The deployed v69 hosted generation run failed before CodeBuild because Nova returned a forbidden proposal wrapper and a secret reference in an unsupported role-policy argument location. This PR will improve the deterministic proposal boundary using the exact safe failure evidence, while preserving strict contract and policy validation.

## Current repo state

Backend main includes the PR #614 prompt/schema guidance. Hosted run `e19340d2-0a8d-4239-90e0-a1094dc4e886` failed with `proposal_invalid`, prompt v69, no artifact, and no CodeBuild or Terraform execution.

## Research / references

- `apps/api/src/davdeploy/terraform_generation.py`
- `apps/api/src/davdeploy/generated_deployment_contract.py`
- Sanitized hosted diagnostics for run `e19340d2-0a8d-4239-90e0-a1094dc4e886`

## Work to be done

- Reproduce the forbidden top-level `proposal` envelope and secret-reference placement with safe offline fixtures.
- Add only deterministic, narrowly bounded normalization where the typed contract remains authoritative.
- Improve structured repair guidance for the exact rejected shapes.

## Acceptance criteria

- [ ] Envelope handling accepts only the exact supported wrapper shape and validates its contents with the unchanged strict contract.
- [ ] RDS secret binding compilation handles only a precisely recognized safe placeholder; arbitrary role policies remain rejected.
- [ ] Regression tests cover both observed failure categories.
- [ ] Focused tests, full verification, documentation conventions, and required CI pass.
- [ ] No authorization, policy, provider, or execution safety gate is weakened.
- [ ] No customer workload approval, apply, or destroy occurs.

## Validation / evidence

Pending implementation.

## Boundaries

No infrastructure or customer workload mutation is in scope. No raw model output or secret values will be recorded.
