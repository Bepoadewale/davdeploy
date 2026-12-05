# ticket676 — classify AWS denial reasons for Lambda preflight

PR: https://github.com/Bepoadewale/davdeploy/pull/676
Branch: `fix/terraform-denial-reason-classification`

## Problem / goal

The v123 plan confirmed the expected plan role but all six Lambda `GetFunction` requests returned `AccessDeniedException`, while IAM simulation allows the action. The generic error label does not say which authorization layer denied access. Extend the preflight to classify safe denial phrases and query the separate function configuration API for key metadata.

## Current repo state

PR #675 merged at `68f2acc1f7c3434d5d2df40f458d934170e44407`. Protected plan `47493926656` confirmed `preflight_identity=expected_plan_role` and `api_status=access_denied` on all six Lambda code reads; Terraform also reported explicit `lambda:GetFunction` denial on `.policy`, `.cognito_link`, and `.cognito_email_sender`. Read-only IAM simulation allows `lambda:GetFunction`; the IAM role has no boundary, and no SCP is attached to the account or root. No code/config KMS metadata was returned. No saved plan or apply occurred.

## Research / references used

- Protected plan `47493926656` safe preflight and Terraform summaries.
- Read-only IAM simulation for `lambda:GetFunction` and role metadata.
- Read-only Organizations checks for account/root service control policies.
- AWS Lambda `GetFunction` and `GetFunctionConfiguration` read APIs; the latter's output can be restricted to `KMSKeyArn`.

## Work planned for the PR

- Classify only known authorization-reason phrases: KMS, identity policy, service control policy, permissions boundary, resource policy, endpoint policy, other explicit denial, or unknown.
- Expand the fixed AWS CLI error pattern to `GetFunction` and `GetFunctionConfiguration`.
- Call both APIs for the six fixed control-plane function names; project only source/config KMS metadata and error code.
- Log a fixed operation label and reason category; never log raw stderr, ARNs, code URLs, or environment values.
- Keep calls non-blocking and avoid IAM permission changes.
- Add tests for fixed reason categories, unknown messages, operation labels, and suppression.
- Use GitHub CI only; no local test suites for the active Nova goal.

## Acceptance criteria

- [x] AWS explicit denial text maps to fixed reason labels, including `kms_access_denied` and identity/policy categories.
- [x] Separate configuration API identifies safe key labels when available.
- [x] The preflight reports expected/unexpected role and operation labels only; raw stderr and identifiers remain suppressed.
- [x] Preflight remains non-blocking and changes no IAM permissions.
- [x] PR-head CI passed on head `1b65c606938338535326f221c8dbb681d521b3c7`, run `47502788356`; merged-main CI pending.
- [ ] One protected plan provides an actionable safe authorization cause; no apply/customer workload action.

## Acceptance status

- [x] AWS denial text maps to fixed reason labels for KMS and authorization-policy categories.
- [x] Separate configuration API identifies safe key labels when available.
- [x] Preflight reports fixed role, operation, error, and key labels; it suppresses raw stderr and identifiers.
- [x] Preflight remains non-blocking and changes no IAM permissions.
- [ ] PR-head and merged-main CI pass; exact run IDs pending.
- [ ] One protected plan provides an actionable safe authorization cause; no apply/customer workload action.

## Tests / validation performed

- No local test suites run, per the active Nova workflow. GitHub CI validation pending.
- Static `git diff --check` passed before commit.

## Evidence files produced

- `docs/tickets/ticket676.md`
- `docs/test/test676.md`
- Private ledger: `/Users/adewale/Projects/DAVDEPLOY_NOVA_GOAL_STATUS.md`

## Boundaries

This is a read-only diagnostic for DavDeploy's control-plane plan role. No permission changes, customer workload actions, approvals, apply, or destroy are included.

## Follow-up work

Use the fixed denial reason and configuration KMS labels to determine the narrow cause. Change permissions only when the exact missing/denied action and key/resource scope are verified.
