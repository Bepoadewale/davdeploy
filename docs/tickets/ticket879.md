# ticket879: teardown records the Kubernetes CloudFront edge

PR: #879
Branch: fix/eks-teardown-edge

## Problem / goal

The first hosted Kubernetes teardown stopped before destroying anything: "blueprint
teardown could not be prepared". Replaying the teardown scope over the EKS plan,
resource by resource, refused one resource:
`aws_cloudfront_distribution.eks_edge` with comment
`davdeploy-<suffix> Kubernetes`. The scope accepted only static-site and
"virtual machine" comments.

## Current repo state

#874 records the cluster, load balancer and target group, but not the edge's comment.

## Research / references used

- The replay over `tests/fixtures/eks/plan.json`: only `eks_edge` was REFUSED.

## Work planned for the PR

- The distribution check also accepts `<tenant> Kubernetes`.
- A test records the whole Kubernetes state and refuses a foreign comment.

## Acceptance criteria

- The EKS state is fully recorded: cluster, distribution, load balancer and
  target group.

## Acceptance status

Met by `test_teardown_scope_records_every_kubernetes_resource`.

## Tests / validation performed

- `pytest` (3228 passed) and `make lint`.

## Evidence files produced

None.

## Boundaries

- Only the exact tenant comment is accepted.

## Follow-up work

- Rerun the hosted teardown.
