# ticket661

PR: #661
Branch: `fix/nova-v109-health-operation-661`

## Problem / goal

The hosted v108 generation run failed after five attempts because the model returned the
database-only `operation` field on other health assertion kinds. Feedback identified only the safe
field path and error category. The goal is to make this narrow, deterministic correction while
preserving strict validation and the review-only boundary.

## Work planned for the PR

- Remove `operation` from non-`database_roundtrip` assertions before typed proposal validation.
- Preserve `operation` on database assertions so its enum remains strictly validated.
- Add regression coverage for mixed kinds, input immutability, and invalid database values.
- Verify through hosted GitHub CI; do not run local test suites.

## Acceptance criteria

- Non-database assertions with this extra field validate after normalization without changing
  their other fields.
- Database roundtrip operations remain present and invalid values still fail closed.
- All required PR checks pass on the final head.
- No customer decision, workload apply, or destroy occurs.

## Acceptance status

In progress. The first hosted run found two gaps in the candidate: evidence for PR #661 was missing,
and both new tests used assertion target types that the typed contract correctly rejects. The tests
now use resource types compatible with their assertion kinds; the next hosted run must confirm this.

## Tests / validation performed

- No local test suite was run.
- `git diff --check` passed for the implementation and test changes.
- Hosted CI run `47406071848`: Ruff passed; 2,343 tests passed and the two new tests failed because
  their resource types were incompatible with the assertion kinds. Local end-to-end verification
  failed on the same tests. Documentation checks required `docs/tickets/ticket661.md`. Policy,
  secrets, supply-chain, cloud-contracts, and Terraform security passed. No local tests were run.

## Evidence files produced

- `docs/test/test661.md`

## Boundaries

No customer workload is planned, approved, applied, or destroyed by this PR. Resume the hosted
acceptance run only after merge, protected control-plane deployment, and read-only preflight.
