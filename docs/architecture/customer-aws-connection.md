# Customer AWS connection

*Current as of 27 December 2026.* The customer guide is [Connect an AWS account](../customer-aws-connection.md). This page describes the contract behind it.

## One stack, nested templates

New connections use `connection_mode = byoc_one_stack` (#884). The Quick Create link creates `davdeploy-Connect-<connection>` from `infrastructure/cloudformation/customer-connect.yaml`, which nests:

- `ConnectionTemplateUrl`: the discovery and plan role template (`davdeployDiscovery-*`, `davdeployPlan-*`);
- `ApplyTemplateUrl`: the deploy role template, `customer-nova-apply-role.yaml`, rendered by `scripts/render_customer_nova_apply_role.py` from the policy builders in `nova_apply_access.py`.

The link also fills in `ConnectionId`, `ExternalId` and the two broker role ARNs. All of them are `davdeploy-api`. Older connections (`byoc_role_contract`) have the same roles in three separate stacks.

Every customer permission change goes into these templates; there are no side stacks ([ADR-016](../decisions/ADR-016-single-customer-stack.md)).

## Moving an earlier connection into one stack

A three-stack connection moves into `davdeploy-Connect-<connection>` without replacing a role, so the role ARNs, the ExternalId and everything deployed stay as they are. An administrator calls `POST /api/v1/cloud-connections/{connection_id}/one-stack-migration` (CLI: `davdeploy migrate-connection --connection-id …`, which saves the script with mode 600). The script holds the connection's ExternalId, like a setup link, so the response is never cached, and MCP does not offer it.

The customer runs the script once in AWS CloudShell in the connection's account (`connection_migration.migration_script`). It:

1. finds the region that holds the stacks, and checks the account;
2. brings each stack to DavDeploy's current template, with the parameters the connect template passes and no stack tags. CloudFormation imports a stack only when its template, parameters and tags match the parent's declaration;
3. creates the parent with an `IMPORT` change set that nests the three stacks (`import_template()`: the connect template's resources with `DeletionPolicy: Retain`, without outputs);
4. updates the parent to the connect template itself, keeping every value.

Then `POST …/one-stack-migration/complete` (CLI: `davdeploy complete-connection-migration`) sets `connection_mode = byoc_one_stack`, so every later role update names the connect stack. A nested stack cannot be updated on its own.

Verified live on the owner's connection `3964addb-…` on 27 December 2026. After the move, discovery verification succeeded with the unchanged ExternalId.

## Trust and sessions

Each role trusts `arn:aws:iam::654654474502:role/davdeploy-api` with `sts:ExternalId` equal to the connection's ExternalId. The ExternalId is held in Secrets Manager, and it appears in the Quick Create URL so that CloudFormation can write the condition. `davdeploy-api`'s own identity policy allows `sts:AssumeRole` only for fixed role-name prefixes, and except for discovery, only with fixed session-name patterns:

| Session name | Role | Purpose |
| --- | --- | --- |
| any (no session-name condition) | `davdeployDiscovery-*` | Read-only inventory |
| `davdeploy-plan-verify-*` | `davdeployPlan-*` | Plan role verification |
| `davdeploy-nova-plan-*` | `davdeployPlan-*` | Run-scoped plan credentials for the plan build |
| `davdeploy-nova-apply-*` | `davdeployNovaApply-*` | Exact-plan apply and destroy, with a plan-scoped session policy |
| `davdeploy-apply-verify-*` | `davdeployNovaApply-*` | Role profile inspection |
| `davdeploy-nova-health-*` | `davdeployNovaApply-*` | The post-apply health gate |
| `davdeploy-spend-*` | `davdeployNovaApply-*` | Spend alerts, through the managed policy `davdeploy-api-spend-alerts` |
| `davdeploy-build-*` | `davdeployNovaApply-*` | Customer builds: start and read the stack's builders, through `davdeploy-runtime-api-customer-builds` |

Cross-account, the broker's identity policy must allow each session name. A same-account test can't show this, because there the role's trust policy alone is enough (#888).

CodeBuild never assumes a customer role. The plan and apply builds receive short-lived credentials from the broker route for their exact active run. The browser, CLI and MCP server never receive STS credentials.

## The deploy role profile

`nova_apply_role_profile.verify_nova_apply_role_profile` checks the role by exact match before each plan, apply and health session. It checks:

- the trust policy and tags;
- the inline policy, which must equal `build_nova_apply_role_policy`;
- the exact set of attached managed policies (`davdeployNovaApplyContainers-`, `-Vms-`, `-Kubernetes-`, `-Spend-`, `-Secrets-`, `-Identity-` and `-Builds-<connection>`), each byte for byte against its builder;
- IAM policy simulation for the actions the plan needs. That is the permission check: it runs in the SQS worker (`run_next_permission_preflight`), because it can take longer than one API request may. `POST …/permission-preflight` queues it and returns 202, and `GET` on the same path returns its result (#938).

The profile version is `NOVA_APPLY_ROLE_PROFILE_VERSION` (`v40`, which adds the customer builders). Any difference raises `NovaApplyRoleOutdatedError`. The API then returns `role_update`: the stack to update, its template URL, and the parameters to set (`ApplyTemplateUrl` for a one-stack connection).

Constraints to know before changing the role:

- **Size limit.** The inline policy is about 10,106 of 10,240 bytes with a 36-character connection ID. New service permissions go in a managed policy in the same stack.
- **Inline ceiling.** The inline policy ends with `Deny NotAction`, which caps every session of the role. A new service must be on that list, or it is denied even when a managed policy allows it (#898).
- **Self-read.** Each managed policy must grant `iam:GetPolicy` and `iam:GetPolicyVersion` on itself and be listed in `build_nova_apply_role_inspection_policy`; otherwise the check reports `UNVERIFIABLE` (#897).

## Customer builds

A customer's Dockerfile or npm scripts run in their own account, never DavDeploy's. The deploy role's template creates:
- two CodeBuild projects, `davdeploy-image-build-<connection>` (privileged, for Docker) and `davdeploy-site-build-<connection>`, with 20-minute build and 15-minute queue timeouts and at most two builds at once;
- their log groups, kept 14 days;
- `davdeployBuilder-<connection>`, the projects' role. It may only write those logs.

The builds run in the stack's own region. Setup links leave that region to the customer's console, so `customer_builds.locate_builder` looks in the deploy region first, then in every CodeBuild region.

DavDeploy starts and reads builds from a `davdeploy-build-*` session of the deploy role. The session policy allows only StartBuild, BatchGetBuilds, BatchGetProjects and StopBuild on those two projects, and FilterLogEvents on their logs. The `-Builds-` managed policy holds the same allows, and `codebuild:*` is on the inline ceiling.

The builder receives the repository, the commit, the GitHub App installation token when the repository is private, and one presigned PUT URL for the run's own key in DavDeploy's bucket. DavDeploy verifies the uploaded archive itself.

Completion events stay on the customer's event bus. Each started build therefore queues a delayed worker message (`davdeploy.customer-build-poll`) every 60 seconds until the build ends. After the queue and build timeouts have passed, the run fails with a reason that names the connection stack.

## Publishing templates

Templates are published at content-hash keys by `infrastructure/terraform/connection-template-host` ([append-only publishing](append-only-template-publishing.md)). Every key that an existing stack or open link may use stays in `retained_template_keys`. CI refuses a template URL variable whose content doesn't match the checked-in template.
