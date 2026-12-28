# test874 — Run Kubernetes workloads on EKS Auto Mode (aws-eks-governed)

Date: 2026-12-26

Execution type: real AWS execution, as recorded in the PR's verification report

Customer repository: none (a control-plane change)

Commit: `e4775f0fb78265f5cc5507048fc55dc1429bfc6a` (merge of `feat/kubernetes` into `main`)

AWS account: the control-plane account

AWS region: `us-east-1`

This report was written after the merge from PR #874's verification report; the PR is the primary record.

## Resources created

Recorded in the commands below.

## Commands executed

- `.venv/bin/python -m pytest -q`: 3226 passed. `make lint`, `.venv/bin/pyright` and `make openapi-check` are clean.
- The local replay of the plan runner gives policy findings `ecr_force_delete_pilot_review`, `eks_origin_http_review` and `eks_public_endpoint_review` only. Pricing is complete at $182.81–$293.18.

## Observed result

- First replay: `aws_eks_cluster.cluster.name is not a provider output`, so the output is now `arn`.
- The configured `kubernetes_workload` gained the push dependency from the image-push waiter, so the block now declares it itself.
- Pricing needed `productFamily = Compute` and the unit `Hours` for the EKS cluster rate.
- Simulation: `eks:CreateCluster` on the cluster ARN was an implicit deny (EKS authorizes it against `*`), so it is allowed on `*` with the tenant's request tag. The listener's create probe moved to its balancer.

## Teardown

- The plan role gets `eks:DescribeCluster` and ELB describes (plan read v1.14, profile v11). Teardown verifies the cluster, its nodes, the ALB and the target group are gone.
- [x] IAM simulator, session over all four ceilings: 100 probed actions allowed. Untagged and foreign-tagged CreateCluster, passing another role, and deleting an untagged ALB are denied.
- The local replay of the plan runner gives policy findings `ecr_force_delete_pilot_review`, `eks_origin_http_review` and `eks_public_endpoint_review` only. Pricing is complete at $182.81–$293.18.
- The hosted Kubernetes deploy and teardown follow this PR; the customer stack update adds the EKS roles and the managed policy.

## Final boundary

- The hosted Kubernetes deploy and teardown follow this PR; the customer stack update adds the EKS roles and the managed policy.
