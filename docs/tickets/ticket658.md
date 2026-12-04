# ticket658 — normalize IAM role name references for inline policies

PR: https://github.com/Bepoadewale/davdeploy/pull/658
Branch: `fix/nova-v106-iam-role-policy-reference`

## Problem / goal

The single hosted v105 request failed terminally with a typed reference from an `aws_iam_role` target to an `aws_iam_role_policy` consumer. Safe feedback identifies the role-policy `role` relation, a `resource_name` reference, and existing role outputs of type `aws_arn`. The AWS provider uses the role name for an inline policy's `role` field. Normalize only this exact edge to the existing role's provider-confirmed `name` output, preserving all resources and IDs and leaving strict validation authoritative.

## Current repo state

- Main includes v105 merge SHA `61b97f339a7f454b6b4ad1ac649c570d29f31062`; its exact-head CI, merged-main CI, protected control-plane release, and one hosted v105 request are complete.
- v105 run `7852f9f3-42c8-4c2a-a57a-3d9acdb3a694` is terminal `proposal_invalid`, no artifact or proposal hash, and must not be replayed.
- Safe failure evidence is recorded in `docs/test/test657.md`; no customer approval or workload action occurred.
- This is a draft bootstrap PR; no v106 hosted request has been sent.

## Research / references used

- [AWS provider 5.100 `aws_iam_role` resource](https://registry.terraform.io/providers/hashicorp/aws/5.100.0/docs/resources/iam_role) lists `name` and `arn` as exported attributes.
- [AWS provider 5.100 `aws_iam_role_policy` resource](https://registry.terraform.io/providers/hashicorp/aws/5.100.0/docs/resources/iam_role_policy) documents the inline policy resource and its role identity.
- Existing `_IAM_ROLE_REFERENCE_GUIDANCE` already states that an inline policy references the role's `name` with `resource_name`; a narrowly typed normalizer can enforce that exact edge before strict validation.
- v105's redacted feedback includes `target_resource_type=aws_iam_role`, `consumer_resource_type=aws_iam_role_policy`, `reference_field_category=other`, `reference_value_type_category=resource_name`, and `declared_output_type_categories=aws_arn`.

## Work planned for the PR

- [x] Add a fail-closed normalizer for a complete typed reference only at `aws_iam_role_policy.arguments.role` targeting an existing `aws_iam_role`; preserve its resource ID, add a provider-confirmed `name/resource_name` output when absent, and normalize the reference to that output.
- [x] Add safe exact field categorization and fixed repair guidance for this relation without exposing IDs, output names, argument values, or model output.
- [x] Add positive and negative regression coverage for the exact edge and malformed, ambiguous, or unrelated references.
- [x] Advance the prompt contract to v106 and update current-version fixtures.
- [x] Record v105's terminal failure in `docs/test/test657.md`; add v106 evidence in `docs/test/test658.md`.
- [ ] Required GitHub Actions pass on the final documentation-updated PR head and merged `main`.
- [ ] Deploy the exact merged control-plane SHA and perform fresh read-only preflight before at most one v106 hosted plan-only request.

## Acceptance criteria

- Only the exact existing IAM role to inline role-policy `role` typed edge is normalized; all other graph shapes remain unchanged.
- The repair uses the exact existing role ID and provider-confirmed `name/resource_name` output; no ARN or literal is substituted.
- Strict typed proposal, provider schema, plan-access, policy, and customer requirements remain authoritative.
- CI passes on final PR head and merged `main`.
- At most one v106 hosted plan-only request follows exact release and read-only preflight. No customer decision, approval, apply, or destroy occurs.

## Acceptance status

- v105's terminal failure and safe categories are documented; it will not be replayed.
- v106 code and regression coverage are pending.
- No v106 hosted request has been sent.

## Tests / validation performed

- No local test suite under the active Nova owner preference.
- `git diff --check` passed after implementation and each corrective commit.
- Initial CI run `47357689638`: six jobs passed; Python and local E2E stopped at Ruff import sorting in `tests/test_terraform_generation.py` before behavioral tests ran. The import order was corrected.
- CI run `47358964126`: six jobs passed; Python and local E2E reached the full test suite and found four regression-fixture issues (invalid hyphenated output labels, a nonexistent request attribute, and an assertion against a sanitized field omitted for the invalid label). The fixtures were corrected to use valid but undeclared output paths and the supplied source revision.
- CI run `47360337423`: six jobs passed; Python and local E2E found the same final test assertion treating arbitrary resource arguments as an attribute model instead of a dictionary. The assertion was corrected to check the full typed-reference dictionary.
- Code-head CI run `47361573603` passed all eight jobs: Python (2,342 passed; one existing Starlette/httpx deprecation warning), local E2E, cloud contracts, docs conventions, policy, secrets, supply chain, and Terraform security. `pip-audit` reported no known vulnerabilities and noted the local `davdeploy` package is not published on PyPI. This documentation update will create a new PR head; final updated-head CI and merged-main CI remain pending.
- Record the final updated-head and merged-main run IDs and outcomes here before review-ready.

## Evidence files produced

- `docs/test/test657.md` — v105 hosted failure and preflight evidence.
- `docs/test/test658.md` — v106 hosted acceptance record.

## Boundaries

Never replay v105 run `7852f9f3-42c8-4c2a-a57a-3d9acdb3a694`. Do not inspect or persist raw model output, customer prompt/payload, credentials, signed URLs, saved-plan bytes, or Terraform state. No customer workload approval, apply, or destroy. Stop at a valid review-only plan.

## Follow-up work

Batch any bounded v106 diagnostics into the next candidate. If a valid review-only artifact is produced, stop at the customer decision boundary and do not approve or apply it.
