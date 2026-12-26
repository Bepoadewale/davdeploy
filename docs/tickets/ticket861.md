# ticket861: Run a container on a virtual machine (aws-ec2-managed blueprint)

PR: #861
Branch: feat/vm-blueprint

## Problem / goal

Customers who ask for a virtual machine (EC2, host-level control) had no
deployable path. The planner never selected `aws-ec2-managed`, and no blueprint,
policy, pricing, apply scope or teardown existed for it.

## Current repo state

Before this PR, `aws-ec2-managed` was only a planning candidate, eligible only
for jobs running longer than 60 minutes and always outranked by App Runner.

## Research / references used

- Local replays of the real plan pipeline (Terraform 1.14.7, AWS provider
  5.100.0) against account 654654474502. They found and fixed, in order: the
  forbidden `user_data` field, launch-template version types, child-ownership
  tags, the IMDS comparison, and pricing ambiguity (EC2 product family; AWS's
  new Multi-AZ gp3 product).
- IAM policy simulator: every apply probe is allowed by the role, container
  and VM ceilings together and by the session. A foreign instance profile, a
  key pair, an untagged terminate and passing another role to EC2 are all
  refused.

## Work planned for the PR

- Blueprint `vm-web-service-v1`, 12 resources:
  - its own VPC, public subnet, internet gateway and routes;
  - a security group that admits only CloudFront's origin-facing prefix list
    on port 80;
  - an ECR repository and the log group `/davdeploy/vm/<name>`;
  - an IMDSv2-only, encrypted gp3 launch template using standard CPU credits;
  - one t3 instance (sized by memory) running as the stack's instance profile;
  - a CloudFront distribution that gives viewers HTTPS.
- The boot script (docker, ECR pull, `--restart=always`, awslogs) is written
  only by the runner, from the template's strictly matched description. Policy
  checks it byte for byte.
- Policy checker `generated_plan_vm_policy.py`. It leaves only review findings
  for the exact shape (plain-HTTP origin, public IPv4 used for egress).
- Pricing: EC2 Linux on-demand rate, the gp3 root volume, and the CloudFront,
  ECR and logs defaults.
- Apply access:
  - `BlueprintApplyScope.vm`, with a tag-bound session (1926 of 2048 bytes)
    and its preflight probes;
  - a new managed ceiling `davdeployNovaApplyVms-<connection>`. It allows
    launches only from tagged templates into tagged subnets and groups, with
    the stack's instance profile and never a key pair, and allows changes only
    to tagged instances and templates;
  - the role profile verifies both managed policies.
- Customer stack: an EC2 instance role and instance profile
  `davdeployEc2Instance-<connection>` (ECR pull on `davdeploy-*`, logs on
  `/davdeploy/vm/davdeploy-*`) and the VM ceiling. Role profile v26, scope v19.
  The live v25 key is retained.
- Plan role: instance and launch-template reads, given to a session only when
  the proposal has an instance. Container sessions are unchanged. Plan read
  v1.12, profile v9.
- Health gate: it probes the VM through its distribution's HTTPS domain.
- Teardown records the instance, launch template, VM log group and
  distribution. A terminated instance counts as gone.
- Planner: a prompt that names a virtual machine, EC2 or host-level control
  sets `requires_host_control`. That selects `aws-ec2-managed` and rejects
  profiles that cannot give the customer a machine.
- The image push is expected only for the VM blueprint's own template, so
  free-form launch templates are unaffected.

## Acceptance criteria

- A request that names a virtual machine plans, prices, passes policy with
  review findings only, and gets apply access within the STS limit.

## Acceptance status

Met locally. The hosted cycle follows deploy and template publish.

## Tests / validation performed

- `pytest`: 3155 passed. New: `tests/test_vm_web_service_blueprint.py`, gp3
  Multi-AZ, planner VM selection, the VM ceiling in the role profile.
- `make lint` and `make openapi-check`.

## Evidence files produced

- `tests/fixtures/vm-web-service/plan.json` and `proposal.json` (local replay).

## Boundaries

- No SSH, no key pairs, no inbound traffic but CloudFront's.
- One instance, with no managed data, jobs or cache yet.

## Follow-up work

- Hosted end-to-end VM deploy and teardown.
