# ticket866: Accept a refreshed VM launch template's unset IPv6 metadata

PR: #866
Branch: fix/vm-refreshed-template

## Problem / goal

A hosted VM replan after a partial apply (everything but the instance and
distribution existed) failed with `PLAN_POLICY_DENIED`. Replaying the exact
hosted input against the real state gave `vm_launch_template_invalid` and
`vm_instance_invalid`, plus `vm_pricing_shape_unsupported`. The refreshed
template reports its unset IPv6 metadata endpoint as `""`, while the IMDS check
accepted only `null` (at create) or `"disabled"`.

## Current repo state

`_metadata_is_imdsv2_only` required `http_protocol_ipv6` in
`(None, "disabled")`. Every later VM plan (updates, teardown) refreshes the
template.

## Research / references used

- A local replay of hosted build 626e4e0c with the project's state from
  `davdeploy-tfstate-654654474502-us-east-1`.

## Work planned for the PR

- `""` counts as off. `"enabled"` is still denied.

## Acceptance criteria

- The replayed hosted update plan passes policy with review findings only,
  prices COMPLETE, and gets apply access.

## Acceptance status

Met locally (review-only, `PRICING COMPLETE 1268 2411`, a 1926-byte apply
session).

## Tests / validation performed

- `pytest` (3165 passed), with a regression test for `""` and `"enabled"`.
- `make lint`.

## Evidence files produced

None.

## Boundaries

- The IPv6 metadata endpoint must still be off.

## Follow-up work

- Hosted VM re-apply.
