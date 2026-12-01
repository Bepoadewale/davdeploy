# ticket615 — Nova proposal boundary follow-up

PR: #615
Branch: `fix/nova-proposal-boundary-615`

## Problem / goal

The deployed v69 hosted generation run failed before CodeBuild. Safe diagnostics report `extra_forbidden` at `proposal` and a secret reference in an unsupported role-policy argument location; raw Nova output was not retained, so the precise wrapper shape is unknown. This PR improves the deterministic proposal boundary and feedback for the observed error, while preserving strict contract and policy validation.

## Current repo state

Backend main includes the PR #614 prompt/schema guidance. Hosted run `e19340d2-0a8d-4239-90e0-a1094dc4e886` failed with `proposal_invalid`, prompt v69, no artifact, and no CodeBuild or Terraform execution.

## Research / references used

- `apps/api/src/davdeploy/terraform_generation.py`
- `apps/api/src/davdeploy/generated_deployment_contract.py`
- Sanitized hosted diagnostics for run `e19340d2-0a8d-4239-90e0-a1094dc4e886`

## Work planned for the PR

- Reproduce the reported top-level proposal-field error and secret-reference placement with safe offline fixtures.
- Add only deterministic, narrowly bounded normalization where the typed contract remains authoritative.
- Improve structured repair guidance for the exact rejected shapes.

## Acceptance criteria

- [x] Envelope handling accepts only the exact supported wrapper shape and validates its contents with the unchanged strict contract.
- [x] RDS secret binding compilation handles only a precisely recognized safe placeholder; arbitrary role policies remain rejected.
- [x] Regression tests cover both observed failure categories.
- [x] Focused tests, full verification, documentation conventions, and diff checks pass.
- [x] All seven required GitHub checks pass on implementation head `31a60ab560be72057a64aee2fd16e474fbb5b8e7`; automated review completed with no findings on that head.
- [x] No authorization, policy, provider, or execution safety gate is weakened.
- [x] No customer workload approval, apply, or destroy occurs.

## Acceptance status

Local implementation and validation are complete. Implementation-head CI and automated review passed; a documentation-only evidence update follows, so its required checks remain pending. Protected release and a fresh v70 hosted plan-only run remain pending.

## Tests / validation performed

- Focused generator suite: 124 passed.
- Full `make verify`: 2,235 tests passed; lint, configuration, OpenAPI, and Compose syntax passed.
- `GITHUB_PR_NUMBER=615 python3 scripts/check_doc_conventions.py` and `git diff --check`: passed.

## Evidence files produced

- `docs/test/test615.md`

## Boundaries

No infrastructure or customer workload mutation is in scope. No raw model output or secret values will be recorded.

## Follow-up work

After merge, deploy the exact reviewed SHA through the protected control-plane release workflow and verify health and package identity. Then make at most one fresh v70 plan-only attempt for a same-content review revision. Do not approve, apply, or destroy the customer workload.
