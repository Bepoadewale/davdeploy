# ticket659 — make IAM inline-policy role binding independent of ARN output

PR: https://github.com/Bepoadewale/davdeploy/pull/659
Branch: `fix/nova-v107-iam-role-policy-normalization`

## Problem / goal

The one v106 hosted request failed terminally with the exact safe category `unknown_reference_output` for `aws_iam_role` -> `aws_iam_role_policy.arguments.role`, reference type `resource_name`. The v106 normalizer also required a declared `arn/aws_arn` output. The inline policy field consumes the provider-computed IAM role name; an ARN declaration is not required. v107 removes that extra precondition and adds bounded, value-free eligibility categories for the role name argument and name output so a future miss is traceable.

## Current repo state

- v106 run `0c4e2d5a-82b4-44a2-9e28-572edf9c22fb` is terminal `FAILED` / `NOVA_GENERATION_FAILED` / `proposal_invalid`, after five attempts. It created no artifact or proposal hash and must never be replayed.
- v105 and v106 evidence is recorded in `docs/test/test657.md` and `docs/test/test658.md`; no customer decision or workload action occurred.
- v106 safe feedback did not include output names; the ARN-output precondition is a plausible blocker, not a proven cause.
- v107 implementation and regression coverage are in this PR. No v107 hosted request has been sent.

## Research / references used

- [AWS provider 5.100 `aws_iam_role` resource](https://registry.terraform.io/providers/hashicorp/aws/5.100.0/docs/resources/iam_role) documents the provider-computed `name` and `arn` attributes.
- [AWS provider 5.100 `aws_iam_role_policy` resource](https://registry.terraform.io/providers/hashicorp/aws/5.100.0/docs/resources/iam_role_policy) defines the inline policy's role identity.
- `docs/tickets/ticket658.md` and `docs/test/test658.md` record the exact v106 hosted result and bounded failure categories without model or customer payloads.

## Work planned for the PR

- [x] Remove the unnecessary existing ARN-output prerequisite from the exact typed role-to-inline-policy normalizer while requiring the existing role's nonempty literal `arguments.name`.
- [x] Preserve the exact reference ID and add only the provider-confirmed `name/resource_name` output when absent; leave ambiguous or malformed name outputs unchanged for strict validation.
- [x] Add value-free categories for whether the role name argument is present and whether its name output is absent, valid, malformed, or ambiguous.
- [x] Advance the prompt contract to v107 and add positive/negative tests, including a role proposal with no ARN output.
- [x] Record v106 terminal evidence in `docs/test/test658.md`.
- [ ] Required GitHub Actions pass on final PR head and merged `main`.
- [ ] Deploy the exact merged control-plane SHA and run fresh read-only Bedrock/IAM/API preflight before at most one v107 hosted plan-only request.

## Acceptance criteria

- Only the existing `aws_iam_role_policy.arguments.role` typed `resource_name` edge to an existing `aws_iam_role` is normalized.
- The normalizer requires an existing nonempty role `arguments.name`, preserves every resource ID, and uses the provider-computed `name/resource_name` output without requiring an ARN output.
- Invalid or ambiguous `name` outputs and unrelated graph shapes remain unchanged; strict proposal/provider-schema/policy/customer validation remains authoritative.
- Sanitized diagnostics expose only fixed categories, never output names, argument values, resource IDs, or model output.
- CI passes on final PR head and merged `main`.
- At most one v107 hosted plan-only request follows exact release and preflight. No customer decision, approval, apply, or destroy occurs.

## Acceptance status

- v107 code and regression coverage are implemented; no local test suite was run under the active Nova owner preference.
- Final-head CI, merged-main CI, protected release, preflight, and at most one v107 hosted request are pending.

## Tests / validation performed

- `git diff --check` passed after the implementation edits.
- No local test suite or direct Bedrock probe was run.
- First final-head CI run `47374093140` passed seven jobs; `cloud-contracts` failed before linting because TFLint's unauthenticated GitHub release metadata request hit the shared-runner API rate limit (HTTP 403). This was CI setup, not a Terraform lint finding. The init step now receives the workflow's read-only `GITHUB_TOKEN`, following TFLint's documented rate-limit guidance.
- Final-head PR run `47375783892` passed all eight checks on implementation commit `59f2253f` (Python, docs conventions, policy, secrets, Cloud Contracts, local end-to-end, supply-chain, and Terraform security). This ticket evidence update requires a final-head rerun; record that run in the PR verification report before review-ready. Record the merged-main CI result in the hosted acceptance ledger after merge.

## Evidence files produced

- `docs/test/test658.md` — v106 release, preflight, and terminal failure evidence.
- `docs/test/test659.md` — v107 hosted acceptance record.

## Boundaries

Never replay v105 run `7852f9f3-42c8-4c2a-a57a-3d9acdb3a694` or v106 run `0c4e2d5a-82b4-44a2-9e28-572edf9c22fb`. Do not inspect or persist raw model output, customer prompt/payload, credentials, signed URLs, saved-plan bytes, or Terraform state. No customer workload approval, apply, or destroy. Stop at a valid review-only plan.

## Follow-up work

If the single v107 request succeeds, stop at the customer decision boundary. If it fails, batch only safe bounded categories into the next candidate; never replay it.
