# ticket658 — normalize IAM role name references for inline policies

PR: https://github.com/Bepoadewale/davdeploy/pull/658
Branch: `fix/nova-v106-iam-role-policy-reference`

## Problem / goal

The single hosted v105 request failed terminally with a typed reference from an `aws_iam_role` target to an `aws_iam_role_policy` consumer. Safe feedback identifies the role-policy `role` relation, a `resource_name` reference, and existing role outputs of type `aws_arn`. The AWS provider uses the role name for an inline policy's `role` field. Normalize only this exact edge to the existing role's provider-confirmed `name` output, preserving all resources and IDs and leaving strict validation authoritative.

## Current repo state

- PR #658 merged as `a9bb77518183e9c08755270d1972bee967a00426`; final PR CI `47364740415` and merged-main CI `47366170121` passed all eight jobs.
- Protected control-plane plan `47367138678` and exact saved-plan apply `47368572297` completed for that merge SHA. Apply changed 8 resources in place, created/deleted none, and completed database migrations.
- Exactly one v106 hosted request ran: `0c4e2d5a-82b4-44a2-9e28-572edf9c22fb`; it failed terminally with `proposal_invalid` and must not be replayed.
- Safe failure evidence is recorded in `docs/test/test658.md`. No artifact, proposal hash, customer decision, or workload action occurred.

## Research / references used

- [AWS provider 5.100 `aws_iam_role` resource](https://registry.terraform.io/providers/hashicorp/aws/5.100.0/docs/resources/iam_role) lists `name` and `arn` as exported attributes.
- [AWS provider 5.100 `aws_iam_role_policy` resource](https://registry.terraform.io/providers/hashicorp/aws/5.100.0/docs/resources/iam_role_policy) documents the inline policy resource and its role identity.
- Existing `_IAM_ROLE_REFERENCE_GUIDANCE` already states that an inline policy references the role's `name` with `resource_name`; a narrowly typed normalizer can enforce that exact edge before strict validation.
- v105's feedback classified the field as `other`; v106 precisely classified it as `iam_role_policy_role`, with target `aws_iam_role`, consumer `aws_iam_role_policy`, reference type `resource_name`, and declared output type `aws_arn`.
- v106 did not retain output names or model output, so the precise failed normalization precondition is unknown. The v106 normalizer required an existing correctly typed ARN output even though the inline policy role edge consumes the provider-computed role `name`; v107 removes this unnecessary prerequisite and records value-free name-argument/output eligibility categories.

## Work planned for the PR

- [x] Add a fail-closed normalizer for a complete typed reference only at `aws_iam_role_policy.arguments.role` targeting an existing `aws_iam_role`; preserve its resource ID, add a provider-confirmed `name/resource_name` output when absent, and normalize the reference to that output.
- [x] Add safe exact field categorization and fixed repair guidance for this relation without exposing IDs, output names, argument values, or model output.
- [x] Add positive and negative regression coverage for the exact edge and malformed, ambiguous, or unrelated references.
- [x] Advance the prompt contract to v106 and update current-version fixtures.
- [x] Record v105 and v106 terminal failures, exact release/preflight evidence, and the safe feedback categories.
- [x] Final PR-head CI, merged-main CI, protected control-plane release, and one v106 hosted request are complete.
- [x] Batch the v106 safe finding into v107 PR #659; do not replay v106.

## Acceptance criteria

- Only the exact existing IAM role to inline role-policy `role` typed edge is normalized; all other graph shapes remain unchanged.
- The repair uses the exact existing role ID and provider-confirmed `name/resource_name` output; no ARN or literal is substituted.
- Strict typed proposal, provider schema, plan-access, policy, and customer requirements remain authoritative.
- CI passes on final PR head and merged `main`.
- At most one v106 hosted plan-only request follows exact release and read-only preflight. No customer decision, approval, apply, or destroy occurs.

## Acceptance status

- v105's terminal failure and safe categories are documented; it will not be replayed.
- v106 is terminally failed; its single request will not be replayed.
- v107 follow-up PR #659 removes the unnecessary ARN-output prerequisite and adds safe eligibility categories.

## Tests / validation performed

- No local test suite under the active Nova owner preference.
- `git diff --check` passed after implementation and each corrective commit.
- Initial CI run `47357689638`: six jobs passed; Python and local E2E stopped at Ruff import sorting in `tests/test_terraform_generation.py` before behavioral tests ran. The import order was corrected.
- CI run `47358964126`: six jobs passed; Python and local E2E reached the full test suite and found four regression-fixture issues (invalid hyphenated output labels, a nonexistent request attribute, and an assertion against a sanitized field omitted for the invalid label). The fixtures were corrected to use valid but undeclared output paths and the supplied source revision.
- CI run `47360337423`: six jobs passed; Python and local E2E found the same final test assertion treating arbitrary resource arguments as an attribute model instead of a dictionary. The assertion was corrected to check the full typed-reference dictionary.
- Code-head CI run `47361573603` passed all eight jobs: Python (2,342 passed; one existing Starlette/httpx deprecation warning), local E2E, cloud contracts, docs conventions, policy, secrets, supply chain, and Terraform security. `pip-audit` reported no known vulnerabilities and noted the local `davdeploy` package is not published on PyPI. The PR description records required checks for the exact current head; merged-main CI remains pending.
- No local test suite was run; CI and hosted evidence are linked above and in `docs/test/test658.md`.

## Evidence files produced

- `docs/test/test657.md` — v105 hosted failure and preflight evidence.
- `docs/test/test658.md` — v106 hosted acceptance record.

## Boundaries

Never replay v105 run `7852f9f3-42c8-4c2a-a57a-3d9acdb3a694` or v106 run `0c4e2d5a-82b4-44a2-9e28-572edf9c22fb`. Do not inspect or persist raw model output, customer prompt/payload, credentials, signed URLs, saved-plan bytes, or Terraform state. No customer workload approval, apply, or destroy. Stop at a valid review-only plan.

## Follow-up work

v107 candidate PR #659 batches the safe field diagnosis and provider-confirmed output fix. If a valid review-only artifact is produced, stop at the customer decision boundary and do not approve or apply it.
