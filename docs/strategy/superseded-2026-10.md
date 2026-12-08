# Superseded strategy notes (October 2026)

These notes were written before 2026-10-08, when davdeploy became the private commercial product. Each was marked superseded on that date and is kept here, unedited apart from heading levels and links, for decision history. Use the current documents in [`docs/product/`](../product/) and the numbered strategy review in this folder instead.

| Note | Superseded by |
| --- | --- |
| [Product vision](#product-vision) | [davdeploy V1 product vision](../product/vision.md) |
| [Ideal customer and realistic scenarios](#ideal-customer-and-realistic-scenarios) | [current ideal customer](../product/ideal-customer.md) |
| [Open-core and commercial boundaries](#open-core-and-commercial-boundaries) | [current open-core boundary](../product/open-core.md) |
| [Product wedge and roadmap](#product-wedge-and-roadmap) | [current roadmap](../product/roadmap.md) |
| [Go-to-market plan](#go-to-market-plan) | the davdeploy commercial-product decision |
| [Career and category-leadership plan](#career-and-category-leadership-plan) | the davdeploy commercial-product decision |
| [Portfolio-to-flagship architecture](#portfolio-to-flagship-architecture) | the davdeploy commercial-product decision |
| [Flagship evolution plan](#flagship-evolution-plan) | the davdeploy commercial-product decision |

## Product vision

> **Historical strategy note.** Superseded on 2026-10-08 by [davdeploy V1 product vision](../product/vision.md). Preserved for decision history only.

### Positioning

**Governed AI Operations Platform**

Give enterprises a single control plane for operating AI workloads across teams, models, agents, clusters, and edge devices without giving every developer, service, or agent broad cloud or Kubernetes administrator access.

### The problem

As organisations move from AI experiments to production, they accumulate:

- multiple model providers and runtime stacks;
- shared GPU/CPU capacity and unpredictable costs;
- developers and agents requesting infrastructure actions;
- model releases that need safe rollout and rollback;
- fragmented audit, policy, reliability, and cost evidence;
- sensitive data constraints and tenant boundaries.

Cloud AI platforms solve portions of this. Enterprises still assemble policy, tenancy, workflow, cost, agent, infrastructure, and operational controls around them.

### Value proposition

> Enable teams and AI agents to consume approved AI capabilities quickly, while centrally enforcing the controls needed for security, reliability, compliance, and cost management.

### What it does

1. Authenticates human, service, and agent requests.
2. Enforces tenant, quota, policy, and approval rules.
3. Routes requests to approved model/runtime capacity.
4. Governs model registration, evaluation, rollout, and rollback.
5. Records operational telemetry, usage, cost allocation, and audit evidence.
6. Helps operators detect and safely remediate bounded failures.
7. Extends the same principles to distributed edge devices where required.

### What it does not do

- Replace a cloud provider, model provider, or Kubernetes distribution.
- Promise universal model quality or eliminate human accountability.
- Grant autonomous agents unrestricted production authority.
- Treat a public demo as production validation.

### One-sentence explanations

Technical: a vendor-neutral, governed AI operations control plane for multi-tenant model, agent, and infrastructure workloads.

Executive: a control centre that lets a company scale AI safely without making every team an AI-infrastructure operator.

## Ideal customer and realistic scenarios

> **Historical strategy note.** Superseded on 2026-10-08 by [current ideal customer](../product/ideal-customer.md). Preserved for history only.

### Initial ideal customer profile

A 50–2,000 person B2B software, fintech, health-tech, logistics, or regulated enterprise organisation that has:

- several teams building AI-backed features;
- shared model/API/GPU capacity;
- Kubernetes or complex cloud infrastructure;
- rising AI cost, reliability, or compliance pressure;
- a platform engineering, SRE, security, or ML platform function.

The first buyer is usually a VP Engineering, CTO, Head of Platform, Head of AI/ML, CISO-sponsored platform leader, or FinOps leader—not an individual application developer.

### Realistic 2,000-person insurance-company scenario

Twelve product teams operate claims summarisation, fraud detection, customer support, internal search, and developer-agent workflows. Each team needs AI capacity but should not receive broad cloud credentials or bypass privacy policy.

1. The claims team requests an approved document-summarisation capability.
2. The platform evaluates team identity, tenant, data classification, model approval, quota, budget, and whether a human approval is needed.
3. It creates or selects a controlled endpoint, issues scoped access, and records an auditable plan.
4. The team receives an API capability, not cluster-admin access.
5. Costs and reliability are attributed to the team, model, and workload.
6. A candidate fraud model is released gradually. If critical-slice quality or latency declines, promotion pauses and the previous version is restored.
7. A developer agent may prepare an infrastructure plan but cannot approve its own protected production request or obtain cloud-admin credentials.

### Buyer outcomes

- Faster delivery of approved AI features.
- Lower blast radius from a bad model, runaway tenant, or over-privileged agent.
- Clearer ownership, cost allocation, and audit evidence.
- Fewer manual platform-team tickets and less infrastructure toil.

## Open-core and commercial boundaries

> **Historical strategy note.** Superseded on 2026-10-08 by [current open-core boundary](../product/open-core.md). Preserved for history only.

### Public / open-source candidates

- Local-first reference implementations and demos.
- SDKs, CLI, sample policy modules, and generic adapters.
- Community edition for a single local or small self-managed deployment.
- Educational documentation and architecture decision records.

### Private / commercial candidates

- Hosted multi-tenant control plane.
- Enterprise SSO/SCIM and advanced role management.
- Managed policy packs and compliance evidence reporting.
- Long-retention audit storage and enterprise administration.
- Production connectors, installation automation, and support tooling.
- Cross-cluster/fleet management, advanced cost optimisation, and proprietary operational analytics.
- Customer configurations, identities, secrets, telemetry, model artefacts, and policies.

### Rule for the current portfolio

Keep the completed portfolio projects public unless a repository contains real customer data, credentials, proprietary code, or a commercial agreement requires otherwise. A public reference implementation creates trust and adoption; it is not the complete product.

Before taking customer data or paid pilots, create a separate private product codebase, choose an appropriate licence with legal advice, establish terms/privacy/security practices, and segregate every customer environment.

## Product wedge and roadmap

> **Historical strategy note.** Superseded on 2026-10-08 by [current roadmap](../product/roadmap.md). Preserved for history only.

### Do not begin as an all-in-one platform

The initial product must solve a painful, bounded workflow better than a customer can assemble themselves.

### Recommended wedge

**Governed multi-tenant AI gateway and model-release controls for Kubernetes-based teams.**

Initial capabilities:

- signed identity and tenant-aware access;
- quotas, concurrency limits, bounded queues, and usage metering;
- approved model aliases and deterministic routing;
- policy-controlled model release, canary, approval, rollback, and audit;
- local/self-hosted deployment with OpenTelemetry/Prometheus evidence.

### Phased roadmap

#### Phase 0 — Evidence (now through completion of public projects)

Finish ten independently runnable public reference implementations. Preserve local-first reproducibility and truthful evidence boundaries.

#### Phase 1 — Flagship MVP

Integrate the narrow gateway + governed model release vertical slice. Obtain design-partner feedback before adding broad functionality.

#### Phase 2 — Paid pilot

Run one customer workflow in a controlled environment. Measure one or two outcomes: quota isolation, approval time, release safety, cost allocation, or incident recovery.

#### Phase 3 — Enterprise product

Add SSO/SCIM, advanced RBAC, durable audit retention, policy packs, deployment connectors, support, and a clear operational ownership model.

#### Phase 4 — Expansion

Add agent governance, remediation, GPU capacity controls, developer portal integrations, and edge fleet operations only when customers validate the need.

### Product rule

Do not copy all source code from the public labs. Reuse proven ideas and stable contracts; build the flagship as a coherent product with its own threat model, tenancy model, release process, licensing, and test strategy.

## Go-to-market plan

> **Historical strategy note.** Superseded on 2026-10-08. Initial adoption is now AI startups and small AI engineering teams. Preserved for history.

### Initial offer

Do not sell a broad "AI platform" first. Sell a scoped outcome:

> Help engineering teams safely operate shared AI workloads with tenant controls, release gates, audit evidence, cost visibility, and rollback.

### Pilot format

1. Assess one AI workload and its approval, tenancy, cost, reliability, and security gaps.
2. Implement one narrow governed workflow.
3. Exercise a success and failure path with the customer.
4. Measure a defined result.
5. Convert successful pilots into an annual subscription, self-hosted licence, managed service, or support agreement.

### Commercial models

| Offer | Buyer outcome | Model |
| --- | --- | --- |
| Hosted control plane | Shared governance and operations | Subscription |
| Enterprise self-hosted | Control in regulated/private environments | Annual licence + support |
| Governance pack | Policy, approval, audit, compliance evidence | Enterprise add-on |
| Operations/FinOps add-on | Cost allocation, SLO, capacity and remediation | Usage or workload tier |
| Edge fleet add-on | Signed models, rollout and local/cloud routing | Active-device tier |
| Services | Deployment and policy design | Fixed implementation fee |

### Early channels

- Technical writing based on genuine local evidence.
- Open-source adoption and contributor relationships.
- AI-platform assessments for startups and regulated companies.
- Platform, SRE, MLOps, cloud-native, and AI governance communities.
- Targeted conversations with CTOs, Heads of Platform, Heads of AI/ML, and security leaders.

### Evidence that matters

One external user who can show a reduced-risk release or clearer cost allocation matters more than another feature list.

## Career and category-leadership plan

> **Historical strategy note.** Superseded on 2026-10-08 by the davdeploy commercial-product decision. Preserved for history.

### Goal

Become the technical leader trusted to define and operate enterprise AI platform capabilities: governance, reliability, delivery, security, observability, cost, and developer experience.

### Near-term target roles

- Staff or Principal AI Platform Engineer
- Founding AI Infrastructure Engineer
- AI Infrastructure / LLMOps Platform Lead
- AI Reliability Engineering Lead
- Platform Engineering Lead, AI
- AI Governance Engineering Lead

### Leadership evidence to develop

- A coherent platform strategy and build-vs-buy framework.
- Adoption and business outcomes, not only technical demos.
- Cross-functional influence with security, legal, finance, data, product, and infrastructure groups.
- Operational leadership: SLOs, incidents, postmortems, capacity, and recovery.
- Mentoring, standards, reusable patterns, and roadmap execution.

### Twelve-month intent

1. Finish and communicate the ten validated reference projects.
2. Build the flagship's narrow MVP, not an oversized monolith.
3. Publish deep technical case studies and give talks/workshops.
4. Obtain external user, design-partner, consulting, or production evidence.
5. Pursue Staff/Principal/founding-lead roles using that operating model.

### Narrative

> I help organisations move from AI experiments to governed, reliable, and cost-aware production systems.

## Portfolio-to-flagship architecture

> **Historical strategy note.** Superseded on 2026-10-08. davdeploy is now the private commercial flagship; public repositories remain independent references.

The public portfolio projects are independent reference implementations. The flagship will consume validated concepts, not blindly merge ten codebases.

| Public project | Flagship contribution |
| --- | --- |
| ai-platform-control-plane | identity, policy, approvals, reconciliation, audit |
| ai-developer-platform | self-service and golden paths |
| multi-tenant-ai-inference-platform | gateway, quotas, routing, metering |
| secure-agent-runtime | bounded agent execution and capabilities |
| model-deployment-control-plane | evaluation, release gates, canary, rollback |
| ai-observability-finops-platform | traces, metrics, cost, SLO evidence |
| ai-infrastructure-auto-remediation-agent | guarded remediation and verification |
| gpu-scheduler-lab | capacity and workload-scheduling patterns |
| secure-mcp-infrastructure-gateway | governed tool access and delegated authority |
| hybrid-ai-edge-platform | fleet model operations and local/cloud routing |

### Long-term conceptual flow

```text
Users, applications, and agents
  -> authenticated multi-tenant gateway
  -> policy, quota, routing, and control plane
  -> model release / serving / compute layers
  -> observability, cost, audit, and bounded remediation
  -> optional edge fleet extension
```

### Integration principles

- Start with one end-to-end vertical slice.
- Prefer stable API/event contracts over shared internal libraries.
- Keep customer data and production configuration isolated.
- Treat every expansion as a separately validated product decision.

## Flagship evolution plan

> **Historical strategy note.** Superseded on 2026-10-08. This repository now contains the first davdeploy implementation. Preserved for history.

### Decision

After the ten public reference implementations are complete, evolve
`multi-tenant-ai-inference-platform` into the public flagship. Its public technical
identity can broaden from a gateway into a **governed multi-tenant AI platform**.

The remaining repositories remain public, independent laboratories and interview
evidence. They do not compete with the flagship or get copied wholesale into a new
monolith.

### Why this repository

It already has the strongest central request path:

```text
tenant identity -> quota/admission -> bounded queue -> model routing
-> real inference -> privacy-safe usage -> telemetry
```

That is the natural entry point for a broader platform spanning model lifecycle,
capacity, policy, reliability, agent governance and, later, edge operations.

### Engineering approach

Build vertical slices around stable APIs and events, preserving the executed local
inference platform at every stage.

1. **Release control** — connect approved model artifacts, offline evaluation,
   canary routing, promotion and rollback.
2. **Governed operations** — add durable plans, policy and approvals for protected
   operational actions.
3. **Capacity and economics** — expose scheduling/admission signals, SLO evidence and
   cost allocation without claiming real GPU measurements where no GPU exists.
4. **Secure agent participation** — let agents use narrowly delegated platform tools,
   not cloud or Kubernetes administrator credentials.
5. **Optional edge extension** — connect fleet-approved artifacts and local/cloud
   routing through a defined adapter, not a mandatory dependency.

Each slice must remain reproducible on a fresh GitHub Actions runner and
independently demonstrable before another is added. The PR's CI result is the
integration proof; a separate local Compose clean-room run is not required.

### Flagship demonstration

```text
tenant requests an approved model endpoint
  -> signed identity, quota and policy
  -> release plan selects a verified candidate
  -> local serving deployment receives canary traffic
  -> traces, metrics, SLO and cost evidence are evaluated
  -> independent approval promotes the candidate or rollback restores champion
```

The deliberate failure demonstration is equally important:

```text
candidate is service-healthy but violates quality or latency gate
  -> rollout stops
  -> prior champion remains active
  -> audit and evidence explain the decision
```

### Boundaries

The public flagship documents technical architecture and executed evidence only.
Commercial positioning, buyer strategy, packaging, pricing and acquisition options
remain in internal planning records. Do not copy those discussions into public READMEs,
issues, source comments or commit messages.
