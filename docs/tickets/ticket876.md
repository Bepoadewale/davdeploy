# ticket876: EKS tag-on-create and the node role's pass to EC2

PR: #876
Branch: fix/eks-create

## Problem / goal

The first hosted Kubernetes apply failed: `EKS CreateCluster 403
AccessDeniedException` (CloudTrail: AccessDenied, no message). Simulating the
live apply role showed `eks:TagResource` explicitly denied by the ceiling's
"owned resources only" deny. A cluster created with tags is also authorized as
TagResource on the new, untagged cluster. The node role could be passed only to
EKS.

## Current repo state

#874 and #875 added the Kubernetes ceiling and the inspection read.

## Research / references used

- `aws iam simulate-principal-policy` on the live apply role:
  `eks:TagResource` explicitDeny; PassRole of both roles to
  ec2.amazonaws.com was implicitDeny.

## Work planned for the PR

- `eks:TagResource` leaves the owned-only deny; the session still pins the
  tenant tag's value. A probe covers tagging the new cluster.
- The node role may also be passed to EC2. The VM ceiling still pins any
  launch's instance profile.
- Role profile v31. Keys 90131534 and 22e45759 are retained.

## Acceptance criteria

- The IAM simulator allows every probed action, including tag-on-create.

## Acceptance status

Met: 101 probed actions are allowed.

## Tests / validation performed

- `pytest` (3227 passed) and `make lint`.

## Evidence files produced

The re-rendered apply role template.

## Boundaries

- No change to the session scope.

## Follow-up work

- Reconcile the failed apply and rerun the hosted cycle.
