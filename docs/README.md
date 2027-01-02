# Documentation map

The [frontend separation audit](MIGRATION_AUDIT.md) records the ownership and
security boundary with the private `davdeploy-frontend` repository. The
strategic review and scale goal are in
[`docs/strategy/10-scale-and-multi-tenancy.md`](strategy/10-scale-and-multi-tenancy.md).
It describes the long-term millions-customer target without claiming that
current infrastructure already operates at that scale.

Start with the [implementation status](IMPLEMENTATION_STATUS.md), [customer beta readiness](CUSTOMER_BETA.md), [Connect an AWS account](customer-aws-connection.md), [frontend/API boundary](architecture/frontend-api-boundary.md), [product flow](product/PRODUCT_FLOW.md), [user stories](product/USER_STORIES.md), [plan approval architecture](architecture/PLAN_APPROVAL_ARCHITECTURE.md), [plan lifecycle](architecture/PLAN_LIFECYCLE.md), [approval RBAC](security/APPROVAL_RBAC.md), [minimum-necessary infrastructure](product/minimum-necessary-infrastructure.md), [the planner](architecture/planner.md), [Nova 2 Lite model boundary](architecture/nova-2-lite.md), [AI engineering practices](architecture/ai-engineering-practices.md), [same-account pilot boundary](architecture/same-account-pilot.md), [append-only CloudFormation template publishing](architecture/append-only-template-publishing.md), [platform runtime readiness](architecture/platform-runtime-readiness.md), [AWS and observability](architecture/AWS_AND_OBSERVABILITY.md), [Day-2 operations](architecture/day2.md), [agent client strategy](product/agent-client-strategy.md), [customer AWS connection](architecture/customer-aws-connection.md), [project spend limits](architecture/spend-limits.md), [application settings and secrets](architecture/app-settings.md), [cloud-pilot design](architecture/cloud-pilot.md), [validation evidence](VALIDATION.md), numbered [customer workload test evidence](test/README.md), PR-numbered [PR tickets](tickets/README.md), and dated status history in `status/` (for example the [completed backlog items](status/completed-backlog.md)).

**Current state (27 December 2026):** customers deploy every blueprint into their own AWS
account through the hosted product. See [implementation status](IMPLEMENTATION_STATUS.md) for the
evidence, [Connect an AWS account](customer-aws-connection.md) for onboarding, and the
[backlog](../CODEX_BACKLOG.md) for open work. Customer AWS access is
[one CloudFormation stack](decisions/ADR-016-single-customer-stack.md), and spend alerts come from AWS
Budgets in the customer's account.

The [composed Nova execution handoff](product/COMPOSED_EXECUTION_GOAL.md) is delivered for the fixed
blueprints. Its remaining gates (client parity, adversarial checks) are in the backlog. The
[AI infrastructure and operations platform goal](product/AI_INFRASTRUCTURE_PLATFORM_GOAL.md) is the
next major goal.
The [Nova catalogue-to-root crosswalk contract](product/NOVA_CATALOGUE_ROOT_BINDING.md)
describes the machine-checked compatibility references in the capability
evidence matrix; it does not authorize runtime dispatch.

[Future evidence contracts](architecture/future-evidence-contracts.md) describe the fixture-only
pricing, observed-output and webhook safety checks that stay distinct from live provider enablement.

The active Resend/Cloudflare setup, aliases, secret boundary, testing and provider-change process
are in [email operations](EMAIL_OPERATIONS.md).

The customer-facing [source and build boundary](customer-source-and-build-boundaries.md) explains
repository access, model input, source retention and the limits of the isolated build path.

The current hosted-control-plane DLQ assessment, incident procedure, recovery-drill boundary, and
customer support handoff are in [operations readiness](OPERATIONS_READINESS.md).

The aggregate customer onboarding, healthy-deployment, repeat-use and support report is defined in
[customer pilot outcome reporting](architecture/customer-pilot-outcomes.md).

The repeatable [development workflow](DEVELOPMENT_WORKFLOW.md) covers batching hosted acceptance
fixes, read-only provider preflight, CI/deployment watchers, and the active Nova validation preference.

The [engineering quality gates](QUALITY_GATES.md) page records what CI enforces today, what remains
planned, and the required PR verification report.

- `product/`: current customer, product, packaging and roadmap material.
- `architecture/`, `security/`, cloud/reliability/GitOps pages: current technical contracts.
- `strategy/`: preserved historical strategy and commercial thinking. It is private and not public-repository material. The numbered review (`01` to `10`) and the decision log stay as separate files; notes superseded on 2026-10-08 are collected in [superseded strategy notes](strategy/superseded-2026-10.md).
- `decisions/`: active architectural decisions, including the [single customer stack](decisions/ADR-016-single-customer-stack.md), [agent and CLI access](decisions/ADR-017-agent-access.md), [provider and private-beta boundaries](decisions/ADR-011-provider-and-private-beta-boundaries.md) and the [separated static frontend](decisions/ADR-012-separated-static-frontend.md).

Every document must clearly say whether a capability is executed locally, simulated, statically validated, planned for a cloud pilot or executed in cloud evidence.

Every PR that performs customer workload testing must also create `docs/test/testN.md`, where `N` is the GitHub PR number. Do not store customer workload run evidence only in `docs/VALIDATION.md`.

Every PR must create a matching `docs/tickets/ticketN.md` file, where `N` is the GitHub PR number. The ticket records the PR goal, current repo state, research, planned work, acceptance criteria, acceptance status, validation, evidence, boundaries, and follow-up work.
