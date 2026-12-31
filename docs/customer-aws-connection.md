# Connect an AWS account

*Current as of 27 December 2026.* You connect an AWS account to DavDeploy with **one CloudFormation stack**. DavDeploy never asks for AWS access keys or administrator access, and you don't install anything or run any commands.

## Connect

1. In DavDeploy, choose **Connect AWS account** and enter the 12-digit account ID.
2. Select **Open AWS setup**. The AWS Console opens a Quick Create page for the stack `davdeploy-Connect-<connection>`, with every parameter already filled in.
3. Review the stack, acknowledge that it creates IAM resources, and choose **Create stack**. You can create it in any region; the roles it makes are global.
4. Return to DavDeploy and select **Verify connection**. DavDeploy assumes the discovery role for a few minutes, reads infrastructure metadata, and stores an inventory snapshot that contains no credentials.

The setup link contains the connection's ExternalId, which CloudFormation writes into each role's trust policy. Treat the link as sensitive until the stack exists.

## What the stack creates

The connect stack nests DavDeploy's reviewed templates, each published at a content-hash URL that never changes. Every role trusts only DavDeploy's API role, and only with this connection's ExternalId.

| Role | What it can do |
| --- | --- |
| `davdeployDiscovery-<connection>` | Read infrastructure metadata and Cost Explorer data. It cannot change anything, read S3 objects, read databases or read secret values. |
| `davdeployPlan-<connection>` | Read the metadata Terraform needs to plan against your account (for example VPCs, clusters and the state of earlier deployments). It cannot change anything. |
| `davdeployNovaApply-<connection>` (the **deploy role**) | Create, change and delete only resources tagged as DavDeploy's, within the limits listed below. |

The deploy role's limits:

- **Inline ceiling.** An inline policy denies every action outside a fixed list.
- **Managed policies in the same stack**, one each for containers, virtual machines, Kubernetes and spend alerts.
- **Workload boundary.** Roles that DavDeploy creates for your workloads must carry the `davdeployNovaWorkloadBoundary-<connection>` permissions boundary.
- **Service roles.** The stack also creates the service roles that ECS, EC2 and EKS need, so a plan never creates general-purpose IAM roles.
- **Per-plan sessions.** For each approved plan, DavDeploy uses the role through a short session whose policy names only that plan's resources.

Before every plan and deploy, DavDeploy checks the deploy role against the exact expected version of its trust, tags, inline policy and managed policies. If anything differs, including a manual edit, the plan stops until the stack is updated.

## When DavDeploy asks you to update the stack

DavDeploy keeps your account's access in this one stack ([ADR-016](decisions/ADR-016-single-customer-stack.md)). When a release needs new permissions, the deploy page and the spend panel show **Your DavDeploy stack in AWS needs its latest update**. The message names:

- the stack to update (a link to it in CloudFormation);
- the template URL to use;
- any parameter to change (for a connect stack, `ApplyTemplateUrl`).

In CloudFormation, choose **Update** → **Replace existing template**, paste the template URL, set any named parameter, and keep every other parameter on **Use existing value** (this keeps your ExternalId). Then acknowledge IAM changes and submit. When the stack reports `UPDATE_COMPLETE`, select **Check permissions** on the deploy page. Spend alerts retry on their own within ten minutes.

Connections made before the one-stack setup have three separate stacks: `davdeploy-Discovery-…`, `davdeploy-Plan-…` and `davdeploy-NovaApply-…`. For those, DavDeploy names the `davdeploy-NovaApply-<connection>` stack and its new template.

## Spend alerts

Spend limits use the deploy role's spend policy, so you don't create anything extra. Once a project with a limit is deployed, DavDeploy creates an AWS Budget named `davdeploy-<project>` in your account, filtered by that project's cost allocation tag. AWS Budgets emails the addresses you chose at 50, 75, 90 and 100 % of actual spend, and when forecast spend passes the limit. DavDeploy sends none of these emails. The budget is deleted after a verified teardown. If your account belongs to an AWS Organization, its management account may have to activate the cost allocation tag; DavDeploy says so when that is the case.

## Disconnect

Tear down every deployment in DavDeploy first and wait for `DESTROYED_VERIFIED`. Resolve any
survivor listed in the teardown result before removing access. Then:

1. In **Connections**, disconnect the AWS account. This deletes the connection's stored ExternalId
   from Secrets Manager and then its connection metadata, so DavDeploy stops using its role ARNs.
   If the ExternalId cannot be deleted, the connection stays and the disconnect can be repeated.
2. In the customer's AWS account, delete the CloudFormation stack
   `davdeploy-Connect-<connection>`. For older connections, delete all three stacks:
   `davdeploy-Discovery-<connection>`, `davdeploy-Plan-<connection>` and
   `davdeploy-NovaApply-<connection>`.
3. Verify CloudFormation reports `DELETE_COMPLETE` for each requested stack and the corresponding
   DavDeploy roles are absent from IAM. For a nested one-stack connection, deleting the parent
   removes its nested role stacks. If deletion fails or a role remains, keep the stack and contact
   support with the response request ID if available; do not manually remove pieces while a
   deployment needs them.
4. In the customer's GitHub organization, uninstall DavDeploy from **Settings → GitHub Apps →
   Installed GitHub Apps** if the app is no longer used by another workspace.
5. To export or delete DavDeploy workspace data, submit the request in **Settings → Workspace
   data**. The worker processes it; a deletion needs the typed confirmation first. See
   [`customer-data-lifecycle.md`](customer-data-lifecycle.md).

Removing the connection record is not proof that CloudFormation roles or the GitHub App were
removed. Verify them in the accounts that own them.

## For DavDeploy operators

- The template host (`infrastructure/terraform/connection-template-host`) publishes each template at a content-hash key. Every key that a customer stack or an open setup link may still use must be kept in `retained_template_keys`. Otherwise the publish plan tries to delete it.
- `scripts/customer-aws-template-host.sh plan|apply` runs that root. After publishing, set the GitHub Actions variables `AWS_CONNECT_TEMPLATE_URL`, `AWS_CONNECTION_TEMPLATE_URL` and `NOVA_APPLY_ROLE_TEMPLATE_URL` to the new URLs, and update DavDeploy's own test connection stacks with **Use existing value** for every parameter.
- The control plane refuses to issue a setup link with a stale template URL (#882).
