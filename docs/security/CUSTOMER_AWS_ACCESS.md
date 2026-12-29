# Customer AWS access

DavDeploy uses customer-owned AWS roles with short-lived role sessions. It does
not ask for long-lived AWS access keys.

## Roles used by the product

- **Discovery role** — installed from the versioned
  `infrastructure/cloudformation/customer-discovery-role.yaml` template. It
  reads account and resource metadata for onboarding and permission checks.
- **Plan-only role** — `davdeployPlan-{connectionId}`. DavDeploy assumes this
  role through its isolated planner with the connection's external ID. Its
  policy is the fixed, region-bounded profile in
  `apps/api/src/davdeploy/nova_plan_role_profile.py`; it is read-only in the
  customer's account.
- **Apply role** — `davdeployNovaApply-{connectionId}`. It is separate from
  discovery and planning. The exact saved plan, cost and policy checks,
  customer approval, and protected apply path are all required before it can
  change workload resources.

The CloudFormation templates are the source of truth for role trust and
permissions. Supported service actions can change as DavDeploy's bounded
workload catalogue grows; the current template URL and role profile are
versioned with each release. Do not add broad administrator access to work
around a missing action.

## Updating a connected account

When DavDeploy identifies a role profile update, use the fresh setup link shown
for that connection. It points to the current immutable CloudFormation
template and the exact stack. Review the displayed account and role, update the
existing stack, and wait for CloudFormation to report `UPDATE_COMPLETE` before
running the connection verification again. The product must verify the
resulting role against the expected account, trust relationship, and policy
profile before planning can continue.

If a permission preflight reports a missing action, follow that connection's
generated update path and re-run preflight. Do not edit the plan, approve a
different plan, or attach an unrelated policy to bypass the check. A plan-only
permission update never grants apply access.

## What the customer approves

Plan generation is read-only. The customer sees the exact proposed resource
changes, pricing evidence and policy findings before approval. Approval is
bound to that plan's immutable digest. Applying it is a separate operation;
DavDeploy does not infer approval from connecting an account or updating a
role.
