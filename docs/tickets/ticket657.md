# ticket657 — combine Nova RDS secret binding and resource rationales

PR: https://github.com/Bepoadewale/davdeploy/pull/657
Branch: `fix/nova-v105-secret-rationale-657`

## Problem / goal

The single hosted v104 request failed after five attempts. Safe feedback showed a secret-like value in Lambda arguments, a secret reference on `aws_iam_role_policy`, and missing rationales across the complete resource graph. Batch the exact managed-RDS-secret binding and rationale fixes into one coherent repair instruction while preserving strict typed validation and the review-only boundary.

## Current repo state

- Main is `3d699a8190562553d71f96cb77f47d9072cbf826`, including v104 role-ARN normalization and the quality-gates workflow.
- Control-plane release plan `47332122506` and exact saved-plan apply `47333319809` passed for that SHA; all six Lambdas match its encrypted release package.
- Exactly one v104 hosted request ran and is terminal `proposal_invalid`; `docs/test/test656.md` records the bounded result. It will not be replayed.
- No customer workload plan artifact, approval, apply, destroy, or resource creation occurred.

## Research / references used

- `apps/api/src/davdeploy/terraform_generation.py` already has fixed RDS managed-secret binding guidance, resource-rationale guidance, and combined guidance for other exact diagnostic combinations.
- `_normalize_nova_managed_rds_secret_consumers` compiles only an explicit top-level binding and remains strict; this PR will not guess IDs or infer a binding from invalid resource arguments.
- `docs/test/test656.md` and the private goal ledger record v104's safe failure categories and timing.

## Work planned for the PR

- [x] Combine the exact `credential_value` (`secret_field` in `resource_argument`) + `invalid_secret_reference_location` (Lambda/policy) + missing-rationale feedback into one fixed repair instruction.
- [x] Require one explicit `managed_rds_secret_consumers` binding with existing resource IDs and the existing `_SECRET_ARN` variable; omit the bound environment entry and omit `aws_iam_role_policy.arguments.policy` so trusted code compiles both.
- [x] Require complete nonempty rationale coverage without adding/removing resources or weakening requirements.
- [x] Add positive and negative regression coverage for exact and unrelated diagnostic combinations.
- [x] Advance the prompt contract to v105 and update current-version fixtures.
- [ ] Required PR and merged-main CI pass; then deploy exact main SHA and make at most one fresh v105 hosted plan-only request.
- [x] Record the terminal v104 result and preserve the no-replay boundary.

## Acceptance criteria

- The exact combined v104 feedback selects one coherent, value-free guidance block for all affected errors.
- Unrelated credential or secret diagnostics retain their existing guidance.
- The explicit binding and provider/contract validation remain authoritative; ambiguous graph shapes fail closed.
- Corrected-head CI run `47342280780` and final-head CI run `47343426842` each passed all eight required jobs; merged-main CI remains pending.
- At most one v105 hosted plan-only request is sent after exact release and read-only preflight; no customer decision, approval, apply, or destroy occurs.

## Acceptance status

- v104 terminal failure is documented in `docs/test/test656.md` and will not be replayed.
- v105 implementation and regression coverage are committed; initial CI found an absent-guidance fixture assertion, fixed in commit `8641a164`. Corrected-head and final-head CI passed all eight jobs in runs `47342280780` and `47343426842` respectively.
- Exactly one v105 hosted request ran and failed terminally with `unknown_reference_output` for the safe pair `aws_iam_role` -> `aws_iam_role_policy`; it will not be replayed. Evidence and the v106 follow-up are in PR #658.

## Tests / validation performed

- No local test suite under the active Nova owner preference.
- `git diff --check` is whitespace-only validation, not a test.
- Required GitHub Actions are the code and integration validation gate. PR evidence will list exact runs and any remaining unverified behavior.

## Evidence files produced

- `docs/test/test656.md` — v104 release and terminal hosted failure evidence.
- `docs/test/test657.md` — v105 hosted acceptance record.

## Boundaries

Never replay v103 run `14fefece-d2e4-43d3-87c0-8e26b8be49a7` or v104 run `ad26a69f-223b-450f-924b-f3bb1e957f88`. Do not inspect or persist raw model output, customer payloads, credentials, signed URLs, saved-plan bytes, or Terraform state. No customer workload approval, apply, or destroy. Stop at a valid review-only plan.

## Follow-up work

The v105 release, preflight, and one hosted request are complete. Its safe IAM role-to-inline-policy output finding is batched into v106 PR #658; do not replay v105.
