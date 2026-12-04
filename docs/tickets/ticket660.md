# ticket660 — preserve safe IAM role normalization diagnostics

PR: pending
Branch: `fix/nova-v108-role-diagnostics-660`

## Problem / goal

The single hosted v107 request failed terminally with `unknown_reference_output` for an IAM role to inline-policy role-name edge. The in-process classifier computes safe categories for the target role's name argument and declared `name` output, but `NovaTerraformGenerationFailed` currently drops them before they reach the durable hosted run record. Preserve only the fixed category values so the next bounded hosted run can identify why the exact deterministic normalizer did not apply.

## Current repo state

- v107 control-plane release is deployed; its one hosted run `dd9b4b9d-86f1-4a9b-9359-eb08e293c066` is terminal `FAILED` / `proposal_invalid` after five attempts.
- Safe feedback identified `aws_iam_role` -> `aws_iam_role_policy.arguments.role`, `resource_name`, and declared output type `aws_arn`; no artifact or customer workload action resulted.
- The run record did not include the role-name argument/output eligibility categories. The exact reason the normalizer skipped the graph is therefore still unproven.
- No local tests or customer workload approval/apply/destroy are authorized for this acceptance path.

## Research / references used

- `docs/tickets/ticket659.md` and `docs/test/test659.md` record v107 implementation and terminal outcome.
- `_unknown_reference_output_categories` computes the two role-name categories in `apps/api/src/davdeploy/terraform_generation.py`.
- `NovaTerraformGenerationFailed.__init__` is the safe allowlist boundary that sanitizes feedback before it is persisted.

## Work planned for the PR

- [ ] Add strict allowlists for the role-name argument and output categories at the `NovaTerraformGenerationFailed` boundary.
- [ ] Add full generation-failure regression coverage proving those categories survive to `validation_feedback`, while IDs, output names, and literal role names remain absent.
- [ ] Advance the prompt version and update relevant fixtures only if behavior or model guidance changes.
- [ ] Record v107 terminal evidence and v108 hosted acceptance in `docs/test/test660.md`.
- [ ] Pass all required GitHub Actions checks on the final PR head and merged `main`.
- [ ] Deploy the exact merged control-plane SHA, perform the read-only preflight, and send at most one fresh hosted plan-only request.

## Acceptance criteria

- Only the enumerated fixed role-name category values survive the diagnostic boundary.
- Full hosted-run feedback exposes the categories needed to distinguish missing/non-string role names and absent/valid/malformed/ambiguous name outputs.
- No model-generated names, values, IDs, payloads, or raw output are exposed.
- CI passes on the final PR head and merged `main`; no local test suite is run.
- At most one v108 hosted plan-only request is made after release and read-only preflight. No customer decision, approval, apply, or destroy occurs.

## Acceptance status

- Draft scope established. Implementation and hosted acceptance are pending.

## Tests / validation performed

- No tests run yet; local test suites are excluded by the active Nova owner preference.

## Evidence files produced

- `docs/test/test660.md` — v108 hosted acceptance evidence, to be added before any hosted request.

## Boundaries

Never replay hosted v107 run `dd9b4b9d-86f1-4a9b-9359-eb08e293c066` or any earlier terminal Nova run. Do not inspect or persist raw model output, customer payload, credentials, signed URLs, saved-plan bytes, or Terraform state. No customer approval, workload apply, or destroy. Stop at a valid review-only plan and the customer decision boundary.

## Follow-up work

Use the newly surfaced categories to select one narrowly justified deterministic normalization or bounded model-guidance change in the next candidate. Do not guess at the unobserved graph shape.
