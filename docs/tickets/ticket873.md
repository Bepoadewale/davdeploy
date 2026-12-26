# ticket873: GPU inference on one NVIDIA T4 (aws-gpu-inference)

PR: #873
Branch: feat/gpu-inference

## Problem / goal

`aws-gpu-inference` was a planning candidate only: no blueprint, and a
placeholder estimate of $780–1650 naming an ALB.

## Current repo state

The VM blueprint (#861 to #872) runs a verified container on one EC2 instance
behind CloudFront, and it has been verified hosted. Fargate has no GPUs.

## Research / references used

- `/aws/service/ecs/optimized-ami/amazon-linux-2023/gpu/recommended/image_id`
  (ami-0dfd5d44fe43c058f, al2023-ami-ecs-gpu, a 30 GB root), which carries the
  NVIDIA driver and container toolkit.
- Price List: g4dn.xlarge Linux On-Demand us-east-1 $0.526/h.
- The test account's G and VT On-Demand quota is 4 vCPUs (one g4dn.xlarge).
- The AWS provider limits a launch template description to 255 characters.

## Work planned for the PR

- `aws-gpu-inference` is a VM profile. It compiles the VM blueprint as a
  g4dn.xlarge from the ECS GPU image, with no T3 credit setting and a 60 GB
  gp3 root.
- The description says "DavDeploy GPU machine:" (242 characters). The boot
  script stops the unused ECS agent, makes sure the AWS CLI is present, and
  runs the container with `--gpus all`.
- Plan policy pins the GPU image, size, volume and absent credits for a GPU
  description, and the T3 shape otherwise.
- Pricing prices g4dn.xlarge and the 60 GB root (`vm_usage`).
- Apply access: the public parameter path is `/aws/service/*` (AWS's public
  data; policy pins the one used), with a probe for the GPU parameter. The
  session is 1968 bytes. Role profile v29, scope v22. Key 4d581615 is retained.
- Planner estimate $390–480 (GPU compute, ECR, CloudFront), with "nvidia" as a
  GPU signal. The blueprint selection gets a GPU-specific task.

## Acceptance criteria

- A real Terraform plan of the compiled GPU blueprint passes policy with
  review findings only, prices COMPLETE, and gets apply access that the IAM
  simulator allows in full.

## Acceptance status

Met locally: `PRICING COMPLETE 38712 41092` ($387–411), and the simulator
gives 0 denials.

## Tests / validation performed

- `pytest` (3201 passed). `tests/test_vm_gpu_blueprint.py` covers template,
  boot script, policy shape and denials, pricing, probes and selection. The
  planner tests use $1000 and $600 budgets.
- `make lint` and `make openapi-check`.

## Evidence files produced

`tests/fixtures/vm-gpu/` (the real plan and proposal) and the re-rendered apply
role template.

## Boundaries

- One T4. Multi-GPU and Kubernetes GPU scheduling are out of scope.

## Follow-up work

- Hosted GPU cycle with Bepoadewale/gpu-inference-demo.
