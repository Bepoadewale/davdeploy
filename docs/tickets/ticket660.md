# ticket660 — preserve safe IAM role normalization diagnostics

PR: https://github.com/Bepoadewale/davdeploy/pull/660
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

- [x] Add strict allowlists for the role-name argument and output categories at the `NovaTerraformGenerationFailed` boundary.
- [x] Add full generation-failure regression coverage proving those categories survive to `validation_feedback`, while IDs, output names, and literal role names remain absent.
- [x] Keep the prompt at v107 because prompt behavior and request schema did not change.
- [x] Record v107 terminal evidence and create the v108 hosted acceptance record in `docs/test/test660.md`.
- [x] Pass all eight required GitHub Actions checks on exact code-and-evidence head `febbb28e19c319b1258fe27881a975c2f33a8ddd` in run `47396335548`.
- [ ] Pass required GitHub Actions on the final documentation head and merged `main`.
- [x] Bound OpenTelemetry API/SDK/exporter below 1.46 and FastAPI instrumentation below 0.67b0; update `uv.lock` to keep package metadata consistent.
- [x] Fix the first docs-conventions failure by adding the required `Commit:` marker.
- [ ] Deploy the exact merged control-plane SHA, perform the read-only preflight, and send at most one fresh hosted plan-only request.

## Acceptance criteria

- Only the enumerated fixed role-name category values survive the diagnostic boundary.
- Full hosted-run feedback exposes the categories needed to distinguish missing/non-string role names and absent/valid/malformed/ambiguous name outputs.
- No model-generated names, values, IDs, payloads, or raw output are exposed.
- CI passes on the final PR head and merged `main`; no local test suite is run.
- At most one v108 hosted plan-only request is made after release and read-only preflight. No customer decision, approval, apply, or destroy occurs.

## Acceptance status

- Code-and-evidence head `febbb28e19c319b1258fe27881a975c2f33a8ddd` passed all eight required CI checks in run `47396335548`; no local test suite was run. OpenTelemetry resolved to 1.45.3 / instrumentation 0.66b3, Python passed (2,343), and local end-to-end and cloud contracts passed. This PR update requires an exact-head rerun; merged-main CI remains pending.
- Hosted acceptance is pending exact-head CI, merge, protected control-plane release, and read-only preflight.

## Tests / validation performed

- `git diff --check` — passed.
- Regression coverage added but not executed locally under the active Nova owner preference. First PR run `47390120225` failed: docs marker corrected; Python suite 2,342 passed / 1 failed on FastAPI telemetry logger signature; local end-to-end failed because the executor did not become ready; all other completed jobs passed. Corrected-head GitHub Actions is the validation gate.

## Evidence files produced

- `docs/test/test660.md` — v107 terminal result and v108 hosted acceptance evidence.

## Boundaries

Never replay hosted v107 run `dd9b4b9d-86f1-4a9b-9359-eb08e293c066` or any earlier terminal Nova run. Do not inspect or persist raw model output, customer payload, credentials, signed URLs, saved-plan bytes, or Terraform state. No customer approval, workload apply, or destroy. Stop at a valid review-only plan and the customer decision boundary.

## Follow-up work

Use the newly surfaced categories to select one narrowly justified deterministic normalization or bounded model-guidance change in the next candidate. Do not guess at the unobserved graph shape.
