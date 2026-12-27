# Product Roadmap

**Status, 27 December 2026.** The Nova-led execution path is live through reviewed
blueprints. Every blueprint has been deployed, health-checked and torn
down through the hosted product, in DavDeploy's account and in a second customer
account ([implementation status](../IMPLEMENTATION_STATUS.md)). The open gates
of the [composed AWS goal](COMPOSED_EXECUTION_GOAL.md) are client parity
(browser, CLI, MCP), adversarial checks, and composing beyond the fixed blueprints.
The near-term work is in the [backlog](../../CODEX_BACKLOG.md): application
secrets, deploy on push, operating live services, spend enforcement, more
regions. The [AI infrastructure and operations platform
goal](AI_INFRASTRUCTURE_PLATFORM_GOAL.md) is the next major goal.

The numbered list below is the original programme; items 2 and 3 are now
delivered for AWS through the blueprints.

1. **Automatic infrastructure programme:** composed capability/module plans → natural-language understanding → universal and specialist module families → live operations → commercial launch. See the [nine-PR programme](automatic-infrastructure-program.md).
2. **V1 foundation:** local intent → plan → policy → approval → bounded execution → observation → destruction.
3. **BYOC execution:** scoped AWS role assumption, live inventory and pricing, profile-specific Terraform rendering, GitHub App, desired-state publication and GitOps observation.
4. **AI runtime controls:** metering, release governance, model quality evidence and cost intelligence.
5. **Business controls:** enterprise identity, policy packs, support and commercial packaging.
6. **Provider-by-provider expansion:** only after the AWS path is proven, add a separately
   validated connection, discovery, pricing, policy, planner, rendering, execution, observation,
   recovery, and support path for each additional provider. See the [provider enablement
   gate](../architecture/provider-model.md#provider-enablement-gate).

The cloud pilot has happened: customer workloads now run in customer AWS accounts through exact-plan approval and verified teardown.

Not V1: multi-cloud execution, physical GPU fleets, edge fleets, model training, Kafka platform, SCIM or full autonomous remediation.

## Transactional email and onboarding

The verified Resend domain and runtime-only SSM key now enable workspace invitation delivery. The
remaining release evidence is a controlled browser journey covering invitation creation, external
delivery, acceptance, Cognito sign-in, workspace resolution, plan creation, approval, and sign-out.
See [email operations](../EMAIL_OPERATIONS.md) for the active configuration, rotation process and
provider-change requirements. Cognito OTP delivery is a separate Resend custom-sender path with
its own KMS and Lambda boundary; it is not the workspace-invitation sender. A controlled OTP
browser journey remains release evidence. SES remains a fallback configuration, not the active
customer-code delivery path.
