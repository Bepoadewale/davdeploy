# ADR-016: One customer stack, updated when permissions change

- Status: Accepted (the owner's decision, 2026-12-27)
- Date: 2026-12-27
- Related: `infrastructure/cloudformation/customer-connect.yaml`, `infrastructure/cloudformation/customer-nova-apply-role.yaml`, `apps/api/src/davdeploy/nova_apply_role_profile.py`, PRs #884, #891, #896–#898

## Context

A customer's AWS access is a set of IAM roles in their own account, created by CloudFormation stacks from DavDeploy's templates. The deploy role is verified by exact match (ADR-015, [customer AWS connection](../architecture/customer-aws-connection.md)). Any new permission therefore makes every existing deploy role "outdated" until its stack is updated.

Spend alerts (#891) first shipped as a separate `davdeploySpend-<connection>` role in its own stack, to avoid making existing deploy roles outdated. That added a second, opt-in stack that every customer had to find and create.

The owner overruled that: "put it in one stack. feel free to change the role. customers can always update stack", and "going forward, it's always going to be a single stack where it will be updated regularly - customers will always have to update their stack if there's any changes."

## Decision

1. Each connection has **one** customer stack. For one-stack connections that is `davdeploy-Connect-<connection>`, which nests the discovery, plan and deploy role templates. For older connections it is the stack that holds the role being changed (`davdeploy-NovaApply-<connection>` for the deploy role).
2. New customer-account permissions are added to those templates, never to a new side stack or an opt-in role.
3. When a change makes existing roles outdated, bump `NOVA_APPLY_ROLE_PROFILE_VERSION`. The product then tells the customer the stack to update, the template URL and any parameter to set (`role_update`). The same instructions appear on the deploy page and in the spend panel.
4. Each feature that needs the deploy role uses its own session name and a session policy limited to that feature. For example, the spend session `davdeploy-spend-*` can reach only budgets and the cost tag.

## Consequences

- One place to review DavDeploy's access, and one stack for customers to update or delete.
- Every permission release asks existing customers for one stack update before their next deploy. DavDeploy blocks the deploy until then and says exactly what to do.
- Published template keys must be retained for as long as any stack or open setup link may use them.
- AWS limits apply to the single deploy role: 10,240 bytes of inline policy and 6,144 bytes per managed policy. Add a managed policy within the same stack when a feature needs room, and keep the inline `Deny NotAction` ceiling up to date.
- The separate spend stack was removed in #896; the owner account's test stack was deleted.
