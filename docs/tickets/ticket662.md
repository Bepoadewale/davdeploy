# ticket662

PR: #662
Branch: `fix/nova-v110-rationale-schema`

## Current repo state

Backend main is `43731710425545de396c25163e1e4d1111d69204`, with the protected control-plane
release deployed. Nova is enabled for review-only plan generation; hosted certification remains
false. The v109 review revision is submitted with no decision and no execution authorization.

## Research / references used

- Sanitized hosted run `46b35c73-8f67-4cf7-baaf-e39188db2095`.
- `GeneratedDeploymentProposal` requires a nonempty rationale on each generated resource.
- `NOVA_TERRAFORM_GENERATION_TASK`, the structured generation schema, and `_sanitize_pydantic_feedback`
  in `apps/api/src/davdeploy/terraform_generation.py`.
- [Amazon Bedrock structured-output JSON Schema support](https://docs.aws.amazon.com/bedrock/latest/userguide/structured-output.html): `minLength` and `maxLength` are unsupported in its schema subset.
- Repository CI checks and the PR verification-report requirements in `docs/QUALITY_GATES.md`.

## Problem / goal

The single v109 hosted request failed before proposal creation. Five generation attempts exhausted
with four value-free `missing` findings at `resources[*].rationale`. No proposal hash, artifact,
Terraform plan, price, or policy result was produced. Improve the structured generation contract so
Nova reliably includes a rationale for every resource without synthesizing customer-facing claims,
weakening typed validation, or changing the review-only boundary.

## Work completed for the PR

- Put the rationale field first in each resource's structured-output schema and strengthened its
  schema description with the exact capability-linked, nonempty requirement. Omitted unsupported
  `minLength`/`maxLength` schema keywords; the typed proposal model continues to enforce 1–500
  characters.
- Kept rationale required by the typed proposal model; deterministic code does not generate or fill
  rationale text.
- Added focused regression coverage for schema ordering/constraints. Existing regression coverage
  verifies missing rationale feedback remains sanitized across multiple resources.
- Advanced the recorded prompt version to `terraform-nova2-contract-v108`.
- Record the v109 hosted outcome and required GitHub Actions results in the PR ticket/evidence.
- Do not run a local test suite for the active Nova acceptance goal.

## Acceptance criteria

- Structured-output schema presents a nonempty, capability-linked rationale as the first required
  field on each resource.
- Typed validation continues to reject missing or empty rationale values; no fabricated fallback is
  introduced.
- Regression coverage confirms the full repeated-missing-field failure remains bounded and
  value-free.
- Required GitHub Actions checks pass on the exact final PR head.
- After merge, protected deployment and read-only preflight precede at most one fresh hosted request.
- No customer decision, workload apply, or destroy occurs.

## Acceptance status

Implementation and regression coverage are present. Required GitHub Actions checks are pending;
hosted generation behavior remains unverified.

## Tests / validation performed

- No local test suite run, per the active Nova goal owner preference.
- GitHub Actions checks have not yet completed on the substantive head.
- Hosted acceptance run `46b35c73-8f67-4cf7-baaf-e39188db2095` failed before proposal creation with
  four `missing` findings at `resources[*].rationale`; sanitized evidence is recorded in
  `docs/test/test662.md`.

## Evidence files

- `docs/test/test662.md`

## Boundaries

This PR changes proposal generation only. The current submitted revision remains undecided and
unexecuted. It does not authorize customer approval, workload apply, or destroy.

## Follow-up work

If the hosted request still fails after this package, use its sanitized terminal diagnostics for the
next bounded fix. Stop the first time a valid, inspectable, costed, policy-checked review-only plan
is available.
