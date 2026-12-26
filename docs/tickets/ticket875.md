# ticket875: the apply role check reads the Kubernetes ceiling

PR: #875
Branch: fix/kubernetes-inspection

## Problem / goal

The first hosted Kubernetes plan's permission preflight returned UNVERIFIABLE
with "dedicated customer apply Kubernetes policy is unavailable". The role
profile now reads three managed ceilings, but the inspection session policy
still allowed `iam:GetPolicy*` on only the container and VM ceilings.

## Current repo state

#874 added `davdeployNovaApplyKubernetes-{connection}`; the customer stack
update created it (version v1, attached to the apply role).

## Research / references used

- `build_nova_apply_role_inspection_policy` is the session policy for the
  preflight's assumed apply role (`integrations.py`).

## Work planned for the PR

- The inspection session can read all three managed ceilings.

## Acceptance criteria

- The inspection session policy names the Kubernetes ceiling's ARN.

## Acceptance status

Met: a new test checks it; the hosted preflight reruns after deploy.

## Tests / validation performed

- `pytest` (3227 passed) and `make lint`.

## Evidence files produced

None.

## Boundaries

- No change to any ceiling or session scope.

## Follow-up work

- Rerun the hosted Kubernetes cycle.
