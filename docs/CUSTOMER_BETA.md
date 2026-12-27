# Customer beta readiness

## Current launch boundary

*Updated 27 December 2026.* DavDeploy is ready for a small, operator-supported design-partner
beta that deploys real applications. It connects a repository and the customer's AWS account, plans
one reviewed blueprint, and prices it. An administrator approves the exact plan; DavDeploy then
applies it with the customer's own deploy role, checks its health, and tears it down with verified
absence. The blueprints are listed in the [README](../README.md#what-it-does).

Present it as approval-gated deployment: nothing changes in a customer account without an
administrator approving that exact plan. Don't present it as autonomous, or as covering workloads
outside the blueprints.

The hosted control plane is operating in `us-east-1` with Cognito identity verification, API
Gateway, Lambda functions, and Aurora PostgreSQL. This is live infrastructure, not fixture-only
evidence. Individual workflow claims remain limited to their recorded evidence.

## Entry criteria before inviting a customer

1. The worker DLQ alarm is investigated and clear. The 2026-10-28 read-only check found zero
   visible or in-flight messages, normal worker/DLQ alarms, and the corrected `bedrock` provider
   configuration. Preserve this result in the operations record; do not replay or remove messages
   without a separately approved incident decision.
2. A customer has an administrator invitation path. The deployed Resend sender is verified and
   active for workspace invitations from `notify@davdeploy.tech`; replies route to
   `support@davdeploy.tech`. Before each beta cohort, run one controlled invitation delivery and
   acceptance check with the intended inbox.
3. Run and record a controlled browser journey on `https://davdeploy.tech`: invitation, account
   creation/sign-in, workspace resolution, plan creation, approval, and sign-out.
4. The customer's GitHub App installation is explicitly approved and limited to its selected
   repositories. The App currently supports read-only analysis; it does not merge or deploy code.
5. The customer has reviewed the one-stack AWS connection template
   ([Connect an AWS account](customer-aws-connection.md)). It creates a read-only discovery role,
   a plan role and a deploy role limited to DavDeploy-tagged resources. The customer understands
   they will update that stack when DavDeploy asks.
6. The workload fits a blueprint and runs in `us-east-1`, the only region the blueprints support
   today. For GPU, the account's G/VT on-demand vCPU quota is at least 4.
7. A spend limit and alert emails are set for each project. AWS Budgets in the customer's account
   sends those alerts; DavDeploy does not.

## Operator-led beta workflow

1. Create the customer organisation and its first workspace administrator through the supported
   operator path.
2. Send a time-limited workspace invitation through the active Resend sender and record the
   delivery/acceptance result.
3. Confirm the user can sign in at the canonical domain `https://davdeploy.tech`. The
   `davdeploy-frontend.pages.dev` hostname is not an authenticated application origin.
4. Guide the customer through GitHub App installation and repository selection, and the
   one-stack AWS connection. Record consent and the selected account, region and repository.
5. Plan, review the cost and permission check, and approve. Then apply, and confirm the
   deployment reports `APPLIED_HEALTHY` with its URL.
6. Support updates and teardown. On teardown, the customer chooses whether to keep the database's
   final snapshot.

## Explicitly unavailable in beta

- Workloads outside the blueprints, and regions other than `us-east-1`.
- Customer-supplied application secrets and environment variables.
- Deploy on push, self-service GitHub App installation initiation, or public webhook delivery.
- Acting on a spend limit (pausing or stopping resources); the limit only alerts.
- Logs, metrics and alarms for a running service in the DavDeploy UI.
- Enterprise SSO, subscription billing, and automated remediation.

## Operational checks

- Monitor the API, database, worker, DLQ, and migration function alarms.
- Keep CORS limited to `https://davdeploy.tech`.
- Keep customer cloud credentials and GitHub App credentials server-side and short-lived.
- Do not treat fixture planning, local dry runs, or plan-only Terraform review as deployment proof; only `APPLIED_HEALTHY` and `DESTROYED_VERIFIED` runs are.

See [operations readiness](OPERATIONS_READINESS.md) for the current DLQ assessment and the
incident, recovery, and support handoff procedures.

## Invitation-delivery cost boundary

The `davdeploy.tech` Cloudflare zone is on the Free plan. Cloudflare Email Routing forwards inbound
operational aliases but does not send transactional email. Resend provides the active sender for
workspace invitations; the verified domain sends from `notify@davdeploy.tech` and uses
`support@davdeploy.tech` as Reply-To. The sending key is held in a Standard AWS SSM SecureString,
which is free at the configured tier and is not stored in Terraform state. Resend plan limits still
apply, so delivery volume and provider limits must be reviewed before any broad launch.
