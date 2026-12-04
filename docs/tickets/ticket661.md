# ticket661

PR: #661
Branch: `fix/nova-v109-health-operation-661`

## Current repo state

The control-plane release at main SHA `32b40f03d783653718621e172064bd7e5bc13acc` is deployed.
Nova remains enabled for review-only plan generation, while hosted certification is false. The
customer revision is submitted without a decision or execution authorization.

## Research / references used

- Sanitized feedback from hosted run `03c244dc-cb45-4515-88fc-821789ffa05d`.
- `GeneratedDeploymentProposal` assertion-kind and target-resource contracts.
- `scripts/check_doc_conventions.py` requirements for PR evidence and ticket files.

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

Ready to merge. Exact evidence-complete head `a21228ed` passed all eight required CI jobs in run
`47411839050`. This includes the `aws_route53_record` TLS target, Python suite, local end-to-end
workflow, cloud contracts, and PR verification report. The PR remains draft until final PR state is
updated.

## Tests / validation performed

- No local test suite was run.
- `git diff --check` passed for the implementation and test changes.
- Hosted CI run `47406071848`: Ruff passed; 2,343 tests passed and the two new tests failed because
  their resource types were incompatible with the assertion kinds. Local end-to-end verification
  failed on the same tests. Documentation checks required `docs/tickets/ticket661.md`. Policy,
  secrets, supply-chain, cloud-contracts, and Terraform security passed. No local tests were run.
- Hosted CI run `47408133338`: documentation still lacked required ticket sections, and Python
  identified the TLS target type as incompatible; the other jobs were still active when this
  correction was prepared. No local tests were run.
- Hosted CI run `47409294343`: Python passed with the corrected target; docs-conventions still saw
  the PR body from before its verification report was added. The PR body is now corrected and
  requires a fresh synchronize run.
- Hosted CI run `47410741561` on `e6aec1b0`: all eight required jobs passed. Python: 2,345 passed,
  one Starlette deprecation warning, and no known vulnerabilities from `pip-audit`. The local
  end-to-end and cloud-contract jobs passed.
- Hosted CI run `47411839050` on exact evidence-complete head `a21228ed`: all eight required jobs
  passed, including documentation conventions and PR verification report. No local tests were run.

## Evidence files produced

- `docs/test/test661.md`

## Boundaries

No customer workload is planned, approved, applied, or destroyed by this PR. Resume the hosted
acceptance run only after merge, protected control-plane deployment, and read-only preflight.

## Follow-up work

After this PR passes hosted checks and merges, deploy the exact main commit through the protected
control-plane plan/apply workflow. Run the read-only Bedrock, IAM, configuration, and product
preflight, then submit at most one new review-only generation request. Stop at the first valid,
inspectable, costed, policy-checked review artifact.
