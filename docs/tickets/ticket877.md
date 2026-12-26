# ticket877: the cluster creator's admin access entry

PR: #877
Branch: fix/eks-access-entry

## Problem / goal

The second hosted Kubernetes apply still failed with `EKS CreateCluster 403
AccessDeniedException`. Reproducing the call on a throwaway role with the same
policies and session (fake subnets, so nothing is created) gave the reason:
"not authorized to perform: eks:CreateAccessEntry on resource:
...:cluster/davdeploy-c17534630b5dfcafebe9 because no identity-based policy
allows" it. Making the creator the only admin creates its access entry and
associates the admin policy as the caller.

## Current repo state

#874 to #876 added the Kubernetes ceiling, its inspection read, tag-on-create
and the node role's pass to EC2.

## Research / references used

- The reproduction on `davdeployEksAuthProbe`. With this change, EKS gets past
  authorization: `InvalidParameterException: The subnet ID ... does not exist`.

## Work planned for the PR

- The ceiling allows `eks:CreateAccessEntry` and `eks:AssociateAccessPolicy`
  on `davdeploy-*` clusters and their access entries. The session adds the
  tenant cluster's access entries (1821 bytes). Probes cover both.
- Role profile v32, scope v24. Key 1b6445d3 is retained.

## Acceptance criteria

- The reproduced CreateCluster passes authorization, and the IAM simulator
  allows every probe.

## Acceptance status

Met: InvalidParameterException (past authorization); 103 probed actions allowed.

## Tests / validation performed

- `pytest` (3227 passed) and `make lint`.

## Evidence files produced

The re-rendered apply role template.

## Boundaries

- No access entry for any principal but the apply role.

## Follow-up work

- Rerun the hosted cycle.
