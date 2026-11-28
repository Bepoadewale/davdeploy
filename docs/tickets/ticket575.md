# ticket575 — Bounded Nova undeclared reference output feedback

PR: #575
Branch: `fix/nova-reference-output-feedback-575`

## Problem / goal

The deployed prompt-v33 hosted plan-only run failed before Terraform planning
with sanitized `unknown_reference_output` feedback. Improve bounded Nova repair
feedback with fixed categories derived from the in-memory proposal, preserving
strict declared-output checks and the exact submitted customer revision.

## Current repo state

- Backend main is PR #574 merge `a7eb8e0191e60a66ca7e8d99466c8a179da4ca04`.
- Prompt v33 is deployed.
- Hosted run `c78f0716-3c34-4110-b273-551e6f2eb0d8` failed before Terraform
  planning with sanitized `unknown_reference_output`; no artifact or workload
  resources were created.
- The new customer revision remains submitted, same-digest, unapproved, and
  `UNEXECUTED_APPROVAL_ONLY`.

## Research / references used

- `generated_deployment_contract.py` enforces declared target outputs.
- `terraform_generation.py` owns bounded validation feedback and prompt versions.
- `docs/test/test574.md` records the preceding hosted v33 result.

## Work planned for the PR

- Add fixed categories for target/consumer resource class, reference type, and
  target-declared output type categories.
- Keep resource IDs, output names, argument paths, and generated values out of
  feedback and diagnostics.
- Bump the prompt and test strict failure, bounded feedback, and redaction.

## Acceptance criteria

- [x] Categories are derived only in memory from a unique, safely resolvable reference.
- [x] Feedback contains no generated resource IDs, output names, paths, or values.
- [x] Unknown categories map to `other`; strict output validation remains unchanged.
- [x] Focused tests, full verification, documentation checks, review, and required CI pass.
- [ ] After deployment, one fresh unapproved same-digest plan-only result is recorded.

## Acceptance status

Implementation, local verification, automated review, and required CI complete.
Deployment and one post-deployment v34 hosted plan-only run remain. No customer
workload has been approved, applied, destroyed, or certified.

## Tests / validation performed

Focused generation, plan-run, and customer-review suites passed 164 tests. Full
`make verify` passed 2,122 tests, Ruff, Actions configuration, OpenAPI, and
Compose syntax. Documentation conventions and diff checks passed. See
`docs/test/test575.md` for the execution boundary.

## Evidence files produced

- `docs/test/test575.md`

## Boundaries

No raw model output, credential, plan value, customer approval, workload apply,
destroy, or certification is part of this PR.

## Follow-up work

Run one post-deployment v34 plan-only attempt on a fresh submitted revision
with the established content digest. Ask the user when an exact plan is ready
for the required human approval decision.
