# ticket777: plan read v1.6 lets a refresh see a deleted event source mapping as gone

PR: https://github.com/Bepoadewale/davdeploy/pull/777
Branch: `fix/plan-session-deleted-mapping-get`

## Problem / goal

After #775–#776, the fresh gate 6 destroy plan failed with `TERRAFORM_PLAN_REJECTED` (Terraform exit 1) during refresh. The state still records the SQS mapping that the interrupted teardown deleted. Lambda authorizes a get of a mapping that no longer exists against `*` (#775), and the plan session allowed the get only on the mapping ARN pattern, so its resource deny refused it. Any plan of a workload whose mapping was removed would fail the same way.

## Current repo state

- `main` after #776. Plan read v1.5; the plan role ceiling already allows `lambda:Get*` on `*`.

## Research / references used

Live probes with a temporary role (`lambda:Get*`/`List*` on `*`, like the ceiling) using the exact session policy built for the certification proposal; the role was deleted afterwards:

- First draft: the deleted mapping was still denied by the new deny. A negated operator (`StringNotLike`) matches when the key is missing, which is the deleted-mapping case.
- Final: deleted tenant mapping gives `ResourceNotFoundException`; the control plane's own existing mapping (another function) gives `AccessDeniedException`.

## Work planned for the PR

- When the proposal has a mapping: allow `lambda:GetEventSourceMapping` on `*`; deny it when `lambda:FunctionArn` is present (`Null: false`) and is not a planned function; exempt it from the resource deny, including the compact network form. The deny survives every size fallback.
- Plan read `nova-plan-read-v1.6` (bound by the plan request). The role profile is unchanged.

## Acceptance criteria

- [x] The composed profile fits 2,048 bytes; the tests assert the deny's condition and the exemption in both deny forms.
- [x] Live probe as above.
- [ ] PR-head CI passes.
- [ ] Hosted gate 6.

## Acceptance status

- Met locally and by live probe.

## Tests / validation performed

- `pytest -q` (2,727 passed), `make lint` and `pyright`.

## Evidence files produced

- `docs/tickets/ticket777.md`

## Boundaries

- One read-only action, bound to the planned functions wherever AWS supplies the function.

## Follow-up work

- Hosted gate 6.
