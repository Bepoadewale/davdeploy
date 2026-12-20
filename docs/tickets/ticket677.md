# ticket677 — simulate Lambda read authorization from plan role

PR: https://github.com/Bepoadewale/davdeploy/pull/677
Branch: `fix/plan-role-iam-simulation-preflight`

## Current repo state

PR #676 merged as `edfa2d923ac16f442c89010e5bc9c1c78f04daa8`; merged-main CI `47504051224` passed. Protected plan `47504633036` confirmed generic `AccessDeniedException` for both Lambda read operations under the expected plan role. No saved plan or apply occurred.

## Problem / goal

Protected plan `47504633036` confirmed the expected GitHub OIDC plan role, but both Lambda `GetFunction` and `GetFunctionConfiguration` were denied for all six control-plane functions with generic, unclassified reasons. Separate read-only IAM simulation allows both actions on those exact function ARNs through AWS-managed `ReadOnlyAccess`; no boundary, SCP, or RCP was found. The workflow configures no session policy. Add a non-blocking IAM policy simulation from the actual assumed role session and emit only fixed, per-function decision labels.

## Research / references used

- Protected plan `47504633036` safe preflight and Terraform diagnostic summaries.
- Read-only IAM role, policy, Organizations, and exact resource/action simulation results.
- [AWS IAM policy simulator documentation](https://docs.aws.amazon.com/IAM/latest/UserGuide/access_policies_testing-policies.html) notes simulator coverage and known differences from live authorization decisions.
- [AWS IAM policy evaluation logic](https://docs.aws.amazon.com/IAM/latest/UserGuide/reference_policies_evaluation-logic.html) covering identity policies, boundaries, Organizations SCPs, and RCPs.

## Work planned for the PR

- Invoke IAM simulation from the protected plan role session for `lambda:GetFunction` and `lambda:GetFunctionConfiguration` on six fixed Lambda resource ARNs.
- Summarize resource decisions, matched policy types, organization/boundary decisions where AWS returns them, and missing-context counts using fixed labels only.
- Suppress ARNs, raw API errors, policy names, and any unexpected resource/action values.
- Keep the simulation read-only and non-blocking; make no IAM or Terraform permission changes.
- Add regression tests for recognized actions/resources, decisions, omitted fields, and identifier suppression.
- Validate through GitHub CI only; do not run local test suites.

## Acceptance criteria

- [x] Same-session simulation emits 12 safe action/function decision rows or a fixed unavailable status.
- [x] Invalid action/resource entries and raw errors never appear in output.
- [x] Preflight remains non-blocking and changes no AWS permissions.
- [x] PR-head CI passed on head `e7ec9a42860072fa305bafac3bbf309583e7def8`, run `47507203066`; merged-main CI pending.
- [ ] One protected plan determines whether actual-session IAM simulation differs from the earlier external simulation. No apply or customer action.

## Current evidence

- Protected plan `47504633036` on merge SHA `edfa2d923ac16f442c89010e5bc9c1c78f04daa8` emitted `preflight_identity=expected_plan_role`; both Lambda API operations returned `access_denied`, `denial_reason=unclassified`, and no KMS metadata for all six labels.
- Terraform safely reported explicit `lambda:GetFunction` denial for the email sender, link, and policy functions. No saved plan was published and no apply ran.
- External IAM simulation allowed both APIs on all six exact resource ARNs. The role has AWS `ReadOnlyAccess`, no permissions boundary, and one inline operations policy. No SCP or RCP is attached to the account or its root; the account is directly under root.
- No IAM permission change is included. The first Nova acceptance gate remains a valid, inspectable, costed, policy-checked hosted review-only plan.

## Acceptance status

- [x] Same-session simulation code emits 12 safe action/function decision rows or a fixed unavailable status.
- [x] Invalid action/resource entries and raw errors never appear in output.
- [x] Preflight remains non-blocking and changes no AWS permissions.
- [ ] PR-head and merged-main CI pass with exact run IDs recorded.
- [ ] One protected plan determines whether actual-session IAM simulation differs from the external simulation.

## Tests / validation performed

- No local test suites run; GitHub CI is the validation path.
- `git diff --check` passed before the ticket convention update.
- PR CI runs `47506054083` and `47506606530` exposed missing ticket markers; those required sections are now present.
- PR CI run `47507203066` passed all eight checks on head `e7ec9a42860072fa305bafac3bbf309583e7def8`.

## Evidence files produced

- `docs/tickets/ticket677.md`
- `docs/test/test677.md`
- Private ledger: `/Users/adewale/Projects/DAVDEPLOY_NOVA_GOAL_STATUS.md`

## Verification report

### Commands and outcomes
- `git diff --check` — pending before commit.
- Local test suites — not run; GitHub CI is the validation path.
- PR-head CI — pending.

### Relevant logs
- Protected plan `47504633036`: expected role; 12 Lambda API probes denied with generic `unclassified`; Terraform summary shows explicit `lambda:GetFunction` denial.
- IAM simulation from `ai-platform-pilot-key` allowed both actions on all six exact function ARNs; no missing context values.

### Unverified behavior
- Whether the actual GitHub role session can call IAM policy simulation and whether its returned decisions differ from the external IAM simulation.
- Whether this evidence will identify a specific cause; no permissions are changed by this PR.

## Boundaries

This is a read-only control-plane diagnostic. No customer decision, approval, workload execution, apply, or destroy is included.

## Follow-up work

Use the protected role-session simulation and live Lambda API outcomes to identify the remaining authorization gap. Only change permissions if a concrete missing action or deny layer is verified.
