# ticket749: grant and verify the star-only actions the blueprint apply needs (apply scope v4)

PR: https://github.com/Bepoadewale/davdeploy/pull/749
Branch: `fix/apply-scope-event-source-mapping-create`

## Problem / goal

With #748 deployed, apply build `b592f1e8` for run 46acbdf9 failed at "approved customer execution role could not be verified".

CloudTrail shows the broker's role-profile check assumed the verify session and ran a burst of `SimulatePrincipalPolicy` calls, one of them throttled. It never assumed the apply session, so no credentials were issued.

Running the same verifier locally against the live role and the approved v3 policy shows the real cause: `lambda:CreateEventSourceMapping` is implicitDeny.

`CreateEventSourceMapping` and `logs:DescribeLogGroups` have no resource-level permissions: AWS evaluates them against `"*"`. In v3 they were granted only on the mapping and log-group ARNs, and `"*"` fell to the compact regional deny. So the apply itself would have failed creating the DynamoDB stream mapping, and reading back its log group. The verifier caught this before any change was made.

## Current repo state

- `main` at `c290c1f` (after #748).

## Research / references used

- CloudTrail for build b592f1e8.
- Local `verify_nova_apply_role_profile` against `davdeployNovaApply-3964addb…`.
- `SimulatePrincipalPolicy` variants: both actions match only on resource `"*"`, and are explicitly denied there by the v3 session policy.

## Work planned for the PR

- Session policy `nova-apply-plan-scope.v4`:
  - The mapping statement's resources become `[event-source-mapping:*, "*"]` under the tenant `lambda:FunctionArn` condition. A create always carries that key.
  - `logs:DescribeLogGroups` is granted on `"*"` (read-only, regional).
  - Both are exempted from the regional deny. Every other action on `"*"` stays denied.
  - 1,899 bytes.
- The verifier probes these two on `"*"`, not on per-resource ARNs that can never match.
- The role ceiling and role profile are unchanged; the template doesn't drift, so the customer stack needs no update.
- The verifier's IAM client gets adaptive retries for simulation throttling.
- The credential-step failure line carries the API's status and refusal reason.

## Acceptance criteria

- [x] The v4 policy built for this tenant verifies locally against the live role: 107 pairs allowed.
- [x] Tests pin the deny exemptions, the condition, and the size in us-east-1 and ap-southeast-2. The full suite passes.
- [ ] PR-head CI passes.
- [ ] After deploy, a fresh plan, approval and apply of revision f2e4cbc8 gets past credential issuance.

## Acceptance status

- Met locally.

## Tests / validation performed

- `pytest -q`, `make lint`, `pyright` and `make openapi-check` pass.
- Template drift check passes.
- Live verifier run.

## Evidence files produced

- `docs/tickets/ticket749.md`

## Boundaries

- The v3 plan approved for artifact 94d46479 cannot be applied; a fresh v4 plan and approval are required, which is the intended effect of a scope version bump.

## Follow-up work

- Rebase the health and teardown branch onto this; its scope becomes v5.
