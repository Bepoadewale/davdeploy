# ticket874: Kubernetes workloads on EKS Auto Mode (aws-eks-governed)

PR: #874
Branch: feat/kubernetes

## Problem / goal

`aws-eks-governed` was a planning candidate only: no blueprint, a placeholder
estimate of $950–1450 naming a GPU node group and Argo CD, and nothing that
could deploy or tear down a cluster.

## Current repo state

The VM blueprint (#861 to #873) runs a verified container on one EC2 instance
behind CloudFront, and is verified hosted. The plan policy had an older
private-cluster-plus-node-group EKS check that no blueprint produced.

## Research / references used

- A local prototype (EKS Auto Mode, Terraform, the Kubernetes API from Python)
  applied and destroyed cleanly: cluster about 13 minutes; a pod on an
  m6i.large registered healthy in a Terraform-owned IP target group through an
  `eks.amazonaws.com/v1` TargetGroupBinding; deleting the objects drained the
  node pool; `terraform destroy` removed all 22 resources.
- Price List us-east-1: EKS standard support $0.10/h; EKS Auto Mode
  management of m6i.large $0.01152/h; EC2 m6i.large $0.096/h.
- EKS authorizes `CreateCluster` against `*` only (no resource type); ELB
  authorizes `CreateListener` on its load balancer.

## Work planned for the PR

- `eks-web-service-v1`: its own VPC with two public subnets, the balancer's
  security group (HTTP from CloudFront's origin-facing prefix list; the pods'
  port into the VPC), the image repository, one Auto Mode cluster with the
  customer stack's cluster and node roles (API authentication, creator as the
  only admin), an internet-facing ALB with the plan's own IP target group, and
  CloudFront in front.
- The cluster's tags `workload:image|port|health` name the workload. The
  runner writes two fixed steps: `kubernetes_workload` applies DavDeploy's
  NodePool (on-demand m6i.large, cpu limit 4), Deployment, Service and
  TargetGroupBinding, and waits for an available pod; `kubernetes_cleanup`
  removes them and waits for the nodes before the cluster, target group and
  balancer group are destroyed (`davdeploy.kubernetes_workload`).
- Plan policy `generated_plan_eks_policy`: the exact shape, including both
  runner steps. A cluster naming a workload is held to it; the old check
  stays for other clusters.
- Pricing: cluster, 1–2 nodes with the Auto Mode fee, 80–160 GB of node disk,
  public IPv4 for nodes and the balancer, ALB hours and LCUs, and CloudFront.
  Real plan: $182.81–$293.18 a month. The planner estimate is $185–300.
- The planner no longer offers Kubernetes for GPU workloads (the node pool has
  no GPUs); GPU goes to `aws-gpu-inference`.
- Apply access: the managed policy `davdeployNovaApplyKubernetes-{connection}`,
  the stack's `davdeployEksCluster-`/`davdeployEksNode-` roles, a 1738-byte
  session, 26 probes, role profile v30, scope v23. `eks:*` and
  `elasticloadbalancing:*` join the inline guard (10223 of 10240 bytes).
- Plan role reads `eks:DescribeCluster` (this cluster's ARN) and ELB's
  describes (unscoped by ELB's design). Plan read v1.14, profile v11.
- Teardown verifies the cluster, its nodes, the balancer and the target group
  are gone.
- The live template keys 26154944 and 1d020503 are retained.

## Acceptance criteria

- A real Terraform plan of the compiled Kubernetes blueprint passes policy with
  review findings only, prices COMPLETE, and gets an apply session that the IAM
  simulator allows in full, while untagged or foreign changes are denied.

## Acceptance status

Met locally: `PRICING COMPLETE 18281 29318` ($182.81–$293.18). The simulator
allows all 100 probed actions and denies the four negative cases.

## Tests / validation performed

- `pytest` (3226 passed). `tests/test_eks_blueprint.py` covers shape, denials,
  runner steps, the Kubernetes step's objects and arguments, apply and plan
  sessions, the ceiling and teardown.
- `make lint`, `pyright` and `make openapi-check`.

## Evidence files produced

`tests/fixtures/eks/` (the real plan and proposal), and the re-rendered apply
role and discovery templates.

## Boundaries

- GPU nodes, more than one service, and Helm charts or manifests from the
  repository.

## Follow-up work

- Hosted Kubernetes cycle, after the customer stack update adds the EKS roles
  and the managed policy.
