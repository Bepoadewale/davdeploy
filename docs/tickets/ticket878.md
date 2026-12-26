# ticket878: Kubernetes health through the CloudFront edge

PR: #878
Branch: fix/eks-health

## Problem / goal

The first successful hosted Kubernetes apply ended APPLIED_UNHEALTHY with no
endpoint. Yet the target group showed the pod healthy, and
`https://d8b0bms5ya1f4.cloudfront.net/healthz` answered 200. The container
health gate reaches a stack through CloudFront only when the state holds an
`aws_instance`. Otherwise it looks for an ECS Express URL, so an EKS stack got
ENDPOINT_UNAVAILABLE.

## Current repo state

#874 to #877 made the cluster and workload apply.

## Research / references used

- The hosted run c84f0d0a: `endpoint: null`, state APPLIED_UNHEALTHY.
- `describe-target-health`: 10.208.21.64 healthy.

## Work planned for the PR

- `aws_instance` and `aws_eks_cluster` are both fronted by CloudFront, and the
  health gate uses the site endpoint for either.

## Acceptance criteria

- A state with an EKS cluster and its distribution is probed at the CloudFront
  URL.

## Acceptance status

Met by a parametrized test covering the VM and Kubernetes cases.

## Tests / validation performed

- `pytest` (3229 passed) and `make lint`.

## Evidence files produced

None.

## Boundaries

- Health only; no change to scope or policy.

## Follow-up work

- Re-run the hosted cycle to record APPLIED_HEALTHY.
