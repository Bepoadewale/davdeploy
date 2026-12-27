# DavDeploy Unified Cloud Platform Engineering, Governance, and Operations Goal

Status: **QUEUED — NOT ACTIVE — BLOCKED ON COMPLETION OF THE EXISTING NOVA GOAL**

This is a future engineering roadmap, not a claim of product readiness and not
implementation authorization. The current Nova-led infrastructure deployment
goal remains the sole active engineering priority. This goal becomes eligible
only after every acceptance criterion in the [active Nova execution
handoff](COMPOSED_EXECUTION_GOAL.md) has been met with evidence and that goal
has been formally closed. Nothing here changes, replaces, or relaxes the Nova
handoff, scope, priorities, or acceptance requirements.

Owner: DavDeploy engineering. No deadline is set. Keep this document at its
current path so existing references remain valid.

## Revision history

- **30 November 2026:** Reframed the previous AI-infrastructure-and-operations
  emphasis as one unified, general-purpose cloud platform roadmap. The new
  roadmap gives greater weight to Senior AI Platform Engineering disciplines:
  governed model access, AI FinOps, evaluation and release engineering,
  agent/MCP infrastructure, security and governance, reliability, and
  developer self-service. AI capabilities now fit into the same workload
  composition and lifecycle as websites, APIs, databases, networking, storage,
  queues, containers, and other infrastructure. DavDeploy's original
  commercial identity and broad workload scope remain intact. The revised
  phase priorities are integrated around that shared lifecycle. Advanced
  multi-node GPU, distributed training, and specialized accelerator work is
  conditional future work rather than a universal completion gate. The
  dependency on genuine completion and formal closure of the active Nova goal
  is unchanged.

## Product objective and identity

DavDeploy is an intelligent cloud deployment and operations platform that
transforms workload requirements into secure, cost-efficient, governed cloud
environments and manages their complete operational lifecycle.

A customer describes the outcome they need. DavDeploy should interpret the
requirements, discover relevant existing resources, select and compose a
suitable architecture, explain trade-offs and costs, enforce policy, obtain the
required authorization, provision and deploy, independently verify readiness,
observe operation, control applicable consumption, evaluate relevant quality,
investigate incidents, recommend improvements, execute authorized changes,
preserve verifiable evidence, and retire owned resources safely.

DavDeploy is **one unified product**. Customers do not classify a project as
“conventional” or “AI” and do not choose between separate planning or execution
engines. A workload with no AI components must remain fully supported. A
workload made only of suitable AI components must be supported where its
profile has passed the relevant gates. A composed workload may combine
applications, infrastructure, databases, networking, storage, serverless
functions, containers, Kubernetes, models, agents, retrieval, MCP tools, and
accelerators. A unified product experience does not require one process or
runtime: service boundaries, trust boundaries, data-plane separation, and
customer isolation remain essential.

**Proposed commercial positioning:** DavDeploy is an intelligent cloud
deployment and operations platform that transforms workload requirements into
secure, cost-efficient, governed cloud environments and manages their complete
operational lifecycle.

The intended customers include technical founders, startups, software
developers, platform and cloud engineering teams, DevOps and Site Reliability
Engineering teams, AI engineering teams, enterprises, and authorized AI
agents. AI Platform Engineering is an important technical specialization; it
does not limit the product's market to AI workloads. This proposal does not
authorize live website, product behavior, or marketing changes.

## Illustrative customer scenarios

These scenarios describe future outcomes, not currently supported combinations
or completed deployments.

1. **Simple website:** a static website, custom domain, secure connectivity,
   and small monthly budget. Choose a minimal suitable design; do not add a
   model, Kubernetes, or GPU without a real requirement.
2. **Full-stack application:** React frontend, Python API, PostgreSQL, Redis,
   background processing, secure networking, and monitoring, composed and
   operated as one workload.
3. **Application with AI:** frontend, API, relational database, object storage,
   document-processing agent, approved model access, project budget, and
   sensitive-data restrictions, governed through the same lifecycle.
4. **Self-hosted inference:** application, justified language model, suitable
   CPU or NVIDIA GPU infrastructure, authenticated inference, monitoring,
   budget/runtime controls, evaluation, and controlled release.
5. **Enterprise composed workload:** microservices, messaging, databases,
   Kubernetes where justified, agents, MCP tools, managed and self-hosted
   models, residency requirements, shared financial controls, approvals,
   audit, and incident management, subject to validated component profiles.

## Current capability and evidence baseline

This is a source-and-documentation snapshot from backend `main` at
`219bd57e968a7e46019947bc408d62ac801fa55e` (PR #606), audited on 30 November
2026. Individual readiness records are dated; their dates and limits govern.
It is not a claim that the newest source is deployed. The Nova handoff and
capability matrices remain authoritative for Nova status. Re-audit all of this
when the future goal becomes eligible; do not promote a capability merely
because it overlaps this roadmap.

| Area | Evidence-based classification at this snapshot | Boundary |
| --- | --- | --- |
| Product/control-plane foundation | **Existing; documented and source implemented.** REST, browser, CLI and MCP share backend authorization and workload contracts. Source includes tenant-scoped records, plans, policy, approval, audit, pricing interfaces, orchestration, and AWS integration seams. | Interface/code availability does not prove a complete customer journey or workload execution. |
| AI planning | **Existing; exercised in customer deployments (updated 27 December 2026).** Bedrock Nova 2 Lite writes the Terraform for each reviewed blueprint under bounded validation and repair, and those plans have been applied in two customer accounts. | This is DavDeploy's internal planning model, not a customer inference gateway or an unrestricted agent. It plans within the blueprints only. |
| Policy, exact plans, and approvals | **Existing; partial, resource-family-specific validation.** The Nova work adds deterministic proposal and actual-plan checks, saved-plan/artifact binding, tenant and account constraints, review state, and explicit execution boundaries. | Rules cover defined shapes; they do not prove all effective permissions, arbitrary graphs, every unknown value, or hosted customer apply. Approval is not execution. |
| Cost and usage | **Existing; incomplete coverage.** Source has plan-bound pricing assumptions and model usage evidence paths for selected services. | Pricing is not complete for all material resources or providers. Estimates, reservations, observed use, reconciled use, and actual bills must remain distinct. Unified atomic workload-plus-model admission and hard billing caps are not established by this evidence. |
| Workload catalogue and composition | **Existing; bounded.** Repository documents 26 architecture entries and 30 Terraform roots as different inventories; the adapter catalogue has its own entries and readiness labels, and execution profiles are another bounded view. | Counts are not interchangeable, nor proof all combinations are executable. Preserve all entries and their actual status; add coverage tests where gaps require them. |
| Direct infrastructure evidence | **Narrow, profile-specific evidence exists.** Repository test records include direct isolated App Runner and other service-specific validation; the Nova evidence matrix identifies selected direct tests and their boundaries. | Direct operator tests are not DavDeploy-driven generic execution or cross-account customer production. A service test proves only its recorded shape. |
| Hosted customer workload lifecycle | **Demonstrated for every blueprint (updated 27 December 2026).** Each blueprint was planned, approved, applied to `APPLIED_HEALTHY` and torn down to `DESTROYED_VERIFIED` through the hosted API, in DavDeploy's account and a second customer account (GPU only in DavDeploy's account). In-place updates are certified for the serverless blueprints. See [implementation status](../IMPLEMENTATION_STATUS.md). | Proven only for the blueprints in `us-east-1`. Browser, CLI and MCP parity, recovery drills and adversarial checks remain open. |
| Runtime model gateway and AI FinOps | **Partial/planned.** Internal model calls, usage metadata, provider seams, policy inputs, and cost hooks exist in bounded forms. | A customer-facing, multi-tenant model gateway with unified runtime authorization, routing, budgets, streaming, cancellation, and complete usage reconciliation is not demonstrated. |
| Release, evaluations, observability, and Day-2 | **Partial/local or planned, depending on component.** The repo contains evaluation, telemetry, agent, incident, and lifecycle foundations. Some flows use fixtures or local evidence. | Local fixture behavior is not customer-side operation. Real workload telemetry, cross-component incident investigation, governed remediation, and end-to-end model release need their own evidence. |
| GPU, Kubernetes AI, and distributed ML | **GPU inference and EKS certified as blueprints (updated 27 December 2026).** GPU inference runs a container on one NVIDIA T4 (`g4dn.xlarge`); `eks-web-service-v1` runs on EKS Auto Mode. | GPU fleets, multi-GPU, GPU on Kubernetes, training and distributed ML are not built. |
| Commercial validation | **Unestablished unless separately evidenced.** | Same-account pilots and synthetic tests must not be represented as independent customer production adoption, revenue, or customer outcomes. |

Useful existing source and evidence to reuse includes `docs/product/COMPOSED_EXECUTION_GOAL.md`,
`docs/product/NOVA_CAPABILITY_EVIDENCE_MATRIX.md`,
`docs/product/EXECUTION_READINESS_MATRIX.md`,
`docs/product/NOVA_CATALOGUE_ROOT_BINDING.md`,
`docs/architecture/adapter-catalogue.md`,
`docs/architecture/provider-model.md`,
`docs/architecture/nova-2-lite.md`,
`docs/architecture/PLAN_APPROVAL_ARCHITECTURE.md`,
`docs/architecture/PLAN_LIFECYCLE.md`,
`docs/architecture/agent-interfaces.md`,
`docs/architecture/day2.md`, and the corresponding implementation and
`docs/test/` records. Treat dated status documents as dated evidence, not live
cloud inspection.

## Mandatory architecture principles

### Minimum necessary infrastructure

Select the simplest and most cost-efficient architecture that satisfies actual
requirements. Kubernetes, GPUs, microservices, vector databases, distributed
computing, managed databases, and expensive monitoring are options, not
defaults. A static site does not need Kubernetes; managed model access does not
need GPUs; a small API does not need a distributed architecture without a
reason.

### Cost-efficient control plane and trust boundaries

Retain the existing serverless control plane unless measured engineering,
operational, security, or commercial needs justify change. Reuse applicable API
Gateway, Lambda, Aurora PostgreSQL, SQS, identity, orchestration, policy, model,
audit, and observability foundations. Do not add continuously running services
just to broaden the stack.

Keep three responsibilities distinct: DavDeploy's hosted control plane;
customer-owned workloads and infrastructure; and explicitly authorized
engineering/validation environments. Expensive customer compute ordinarily
runs in customer-authorized accounts. Do not route every customer application
or model request through DavDeploy. Place specialized gateways and runtime
services where latency, streaming, privacy, residency, isolation, availability,
and cost support them.

### Deterministic authority and shared contracts

AI may interpret, recommend, generate, explain, help evaluate, and propose
bounded repair. Deterministic software owns tenant authorization, policy,
financial admission, credential issuance, infrastructure permissions,
actual-plan validation, approval verification, execution, protected releases,
rollback decisions, and evidence. A model cannot approve its own work or gain
unrestricted shell, Terraform, Kubernetes, cloud, administrative, or customer
secret access.

Extend the existing organization, workspace, project, environment, workload,
component, dependency, plan, inventory, budget, policy, approval, release,
incident, audit, ownership, and status contracts. Do not duplicate identity,
planning, architecture selection, pricing, policy, approval, execution, model
integration, audit, release, or Day-2 systems. Use specialized adapters only
behind defined shared interfaces.

### AWS first, provider-neutral where justified

AWS remains the initial executable cloud. Keep provider-neutral contracts only
where useful. A new provider requires customer demand and a complete, validated
path for identity, discovery, region and quota checks, current pricing, policy,
planning, execution, observation, recovery, cleanup, and support. Do not add
providers just for a selector or diagram.

---

# Revised future implementation roadmap

All eight phases below are **queued**, not started by this revision. Dependencies
may change the implementation order when documented, but must not bypass
security, authorization, financial, or evidence requirements. Implement one
integrated platform, not eight disconnected products.

## Phase 1 — Intelligent Workload Composition and Governed Service Gateways

**Objective:** extend Nova's workload-planning foundation into richer
composition for ordinary application infrastructure and, when needed, model,
agent, retrieval, and MCP components.

Preserve the full existing architecture catalogue, execution profiles, root
map, and compatibility contracts. The 26 architecture entries and 30
Terraform roots are different inventories; keep their mappings explicit.
Expand typed composition for compatible components, dependencies, service and
data relationships, network paths, identities, runtime configuration,
security, cost, observability, model and agent needs, component readiness, and
whole-workload readiness. A document agent may depend on an API, object store,
database, queue, and approved model in the same composed workload.

Extend the existing provider abstraction without conflating three types of
model use: DavDeploy's internal planning calls, customer application inference,
and a customer's own model endpoint. Do not expose internal Nova planning as
an unrestricted inference service. Where a customer-facing gateway is
justified, evaluate Bedrock, Nova, authorized Anthropic/OpenAI-compatible
providers, and customer-hosted vLLM or other endpoints. Provider choices,
processing location, and cross-region inference behavior must be verified, not
inferred from the AWS resource region.

A suitable governed gateway may need tenant authentication and project roles,
versioned provider configuration, approved model catalogues and capability
discovery, routing, OpenAI-compatible APIs, streaming, request/response bounds,
customer-owned credentials, token accounting, rate/concurrency limits,
bounded queues, backpressure, deadlines, cancellation, circuit breakers,
approved fallback, and cost-, policy-, privacy-, and residency-aware decisions.
Use only capabilities required by supported workloads. Sensitive-data
identification and redaction are imperfect controls and require evaluation;
do not promise that all disclosure is prevented.

**Acceptance:** existing non-AI composition remains intact; representative
composed specs include model/agent components and typed dependencies; at least
one real authorized customer workload integration uses the supported gateway
path; unauthorized tenant/model/provider/region requests are denied; applicable
streaming, timeout, cancellation, failure, and fallback behavior is tested;
usage and privacy-safe evidence are recorded. This does not certify every
provider or arbitrary composition.

## Phase 2 — Unified Infrastructure and AI FinOps

**Objective:** make financial decisions coherent across a workload's applicable
cloud resources, model use, retrieval, and agent activity.

Use versioned, timestamped prices and explicit usage assumptions for compute,
storage, networking, databases, messaging, serverless, containers, Kubernetes,
GPU, model requests and tokens, embeddings, retrieval, tool calls, background
work, and evaluation. Show ranges, unknowns, estimates, reservations, observed
consumption, reconciled usage, and actual billed amounts distinctly. Include
material supporting and idle costs. An estimate is not a billing cap; AWS
Budgets and delayed bills do not guarantee a hard ceiling.

Implement transactional admission only where DavDeploy has real authority.
Evaluate organization/workspace/project/environment budgets, justified
model/agent limits, resource and runtime bounds, atomic reservations, usage
reconciliation, reservation expiry, interrupted-operation recovery, audited
overrides, and concurrent requests. For example, with a $100 project budget,
$85 consumed and $10 reserved, an $8 reservation must be rejected; two
concurrent requests must not both spend the same remainder. Verify whether
Aurora transaction guarantees suffice before introducing Redis or another
state service.

Support appropriate alerts and circuit-breaker actions: reject new usage,
route only to an approved equivalent fallback, limit agents, reduce
non-critical work, expire resources, or request an authorized shutdown or
budget increase. Never select a cheaper model that violates quality, privacy,
residency, or security requirements. Bound model calls, tokens, tools, retries,
concurrency, and agent duration to avoid loops. For infrastructure, govern
resource counts/families/regions, accelerator type, lifetime, idle detection,
quotas, and cleanup.

**Acceptance:** a composed plan has a traceable cost estimate; applicable
infrastructure and AI usage is attributed; concurrent admission cannot
oversubscribe reservations; interrupted operations do not leak reservations;
exhausted budgets block unauthorized new work; overrides are authorized and
audited; resource expiry and cleanup are independently verified; estimates
remain distinguishable from observed and billed amounts.

## Phase 3 — Unified Release Engineering and Evaluation

**Objective:** govern application, infrastructure, model, prompt, agent, and
configuration changes through compatible release and approval contracts.

Version relevant artifacts: application revision, image and infrastructure
digests, Terraform modules and plan, migrations, model/version/configuration,
prompt, agent workflow, MCP tool definitions, retrieval configuration,
policy, evaluation dataset, and runtime configuration. Test according to the
change: unit/integration/security/API/migration/performance tests; provider plan
and policy checks; or model response, structured output, prompt regression,
agent completion/tool-call, injection/unauthorized action, sensitive-data,
retrieval relevance/grounding, latency, throughput, token, and cost evaluation.
Use deterministic assertions where possible and identify human/model judgment
as such. Evaluate pytest, Promptfoo, MLflow, and provider-native tools only
when they add value; no tool is mandatory by name.

Use the shared sequence: identify immutable artifacts; run applicable tests
and evaluation; enforce deterministic policy; assess cost and risk; create an
immutable release manifest; obtain required approval; separately authorize
execution; deploy; independently verify; promote or roll back; preserve
evidence. Approval is not a mutation. A change in any approved artifact
requires renewed validation and authorization. Rolling, canary, blue-green, or
sequential releases are workload-dependent. Do not promise zero downtime or
assume a stateful database change can be reversed by rolling back code.

**Acceptance:** representative application/infrastructure and AI-related
releases complete their appropriate gated paths; deployed artifacts match the
approved digests; invalid/stale/changed candidates are rejected; an unhealthy
supported candidate can be rolled back safely; post-deployment behavior and
release/evaluation evidence are independently available to authorized users.

## Phase 4 — Unified Policy, Security, Governance, and Audit Evidence

**Objective:** extend existing policy and authorization across infrastructure,
application releases, model access, agents, and financial decisions.

Reuse existing OPA, policy, approval, and authorization mechanisms. Evolve
versioned workspace policies for actual-plan checks, IAM and network bounds,
encryption, secret handling, tenant isolation, data classification, model and
provider allowlists, residency, agent tools and authority, separation of
duties, protected-action approvals, budget policy, exceptions, integrity, and
retention. Exceptions need an authorized actor, reason, scope, expiry, and
recorded decision. No policy exception silently changes execution-role
boundaries.

Provide authorized JSON evidence exports and human-readable reports where
useful: organization/workspace/project/environment, workload and architecture,
release and requester/approver identities, exact approval scope, policy version
and results, artifact/plan digests, evaluation and financial evidence,
execution and observation timestamps, resources, runtime decisions, incidents,
remediation/rollback/cleanup, retention, and known limitations. Investigate
signed manifests, hashes, append-only audit, KMS signing, independently
verifiable evidence, and immutable retention (including S3 Object Lock) where
requirements justify them. A signature on a PDF alone does not make the source
audit history immutable.

Distinguish technical enforcement, evidence integrity, organizational
accountability, compliance support, formal compliance, and independent
certification. Never claim automatic GDPR, EU AI Act, ISO, SOC 2, or other
certification. Legal mappings need current authoritative sources, assumptions,
and appropriate review.

**Acceptance:** unauthorized operations are denied; exceptions and protected
actions are attributable; evidence matches actual execution and can be
independently checked; cross-tenant evidence access is denied; retention and
delete controls are documented and tested; governance claims stay within
verified technical and legal boundaries.

## Phase 5 — Developer Self-Service, Workload Templates, and Agent Infrastructure

**Objective:** make safe, repeatable workload delivery available through the
existing product interfaces without asking developers to solve every
infrastructure detail.

Add validated, composable golden paths as evidence supports them: static sites,
frontends, APIs, full-stack services, databases, storage, serverless, messaging,
background jobs, containers, Kubernetes, chatbots, RAG, document processing,
agents, MCP servers, managed model access, CPU/GPU inference, evaluation
services, and other catalogue workloads. There is one catalogue and one
workload experience, not conventional and AI template portals. A pattern
includes appropriate security, policy, cost, monitoring, and operations.

Extend the existing frontend, REST API, CLI, and MCP for supported requests,
projects/environments, composition, account/repository connections, model
catalogue, configuration, usage and budget visibility, deployment state,
evaluation, release history, incidents, generated integrations, and safe
self-service. Keep backend authorization authoritative.

Extend agent/MCP foundations with scoped identities, approved tool registries,
tool authorization and schema validation, human approval for protected
operations, bounded execution, durable state, leases, idempotency, checkpoints
where needed, timeouts, cancellation, retry limits, secret isolation, safe
recovery, and telemetry. A model's request to act is not authority to act.
For a workload requiring RAG, support appropriate ingestion, parsing,
chunking, embeddings, vector storage, retrieval, document-level access,
source attribution, evaluation, retention/deletion, and cost monitoring. Pick
the minimum suitable design; do not add a vector database by default.

**Acceptance:** supported patterns can be requested and composed, including
workloads with no AI; controls apply by default; a permitted agent tool succeeds
and unauthorized access fails; interruption recovery and tenant isolation are
verified; self-service demonstrably reduces repeated manual configuration for
the tested patterns.

## Phase 6 — Unified Observability, Reliability, and Day-2 Operations

**Objective:** correlate real workload behavior across infrastructure,
applications, models, agents, and cost without creating disconnected incident
systems.

Reuse OpenTelemetry and existing monitoring foundations. Evaluate current
OpenTelemetry GenAI semantic conventions and record the convention version.
Where supported and useful, observe application traffic/errors/latency,
throughput/dependencies/logs/traces/releases; infrastructure CPU/memory/disk,
network, database, queues, Kubernetes, lifecycle and configuration; model
requests/errors/tokens/time-to-first-token/output speed/latency/throughput,
queues, provider and GPU behavior; agent duration/model/tool calls/retries/
failures/completion/timeouts/cost; and estimated/observed/reconciled financial
use. Provide health, readiness, dependency checks, SLOs/error budgets, alerts,
incident classification, and correlation where justified. Do not collect raw
prompts, responses, credentials, or customer data by default. Restrict network
probes and telemetry to authorized tenant resources.

Day-2 changes follow: signal → evidence → diagnosis → bounded recommendation →
policy/security and financial assessment → exact change plan → required
approval → separate execution authorization → independent verification →
rollback or further investigation → durable incident/audit evidence. AI may
help diagnose and propose; it cannot invent observations or execute
unrestricted remediation. Recovery of configuration and restore of customer
data are separate; Terraform rollback is not a database recovery plan.

**Acceptance:** real workload telemetry is recorded and correlated; controlled
failures produce useful evidence; representative cross-component incidents
can be investigated; anomalies are identifiable; one authorized corrective
action is independently verified; failed remediation and data recovery have
observed, safe outcomes; telemetry preserves privacy and tenant boundaries.

## Phase 7 — Expanded Governed Workload Execution

**Objective:** add justified execution profiles to the existing catalogue and
engine, not a second engine. Keep all existing static, serverless, backend,
container, VM, database, storage, messaging, networking, batch, Kubernetes,
and other documented workload categories with honest readiness labels.

Where justified, expand managed model services, serverless AI applications,
CPU inference, container inference, RAG, agents, MCP, evaluation workloads,
standalone GPU EC2, and Kubernetes AI. Integrate new components with existing
application and infrastructure composition where the profile supports it.

For single-node GPU inference, prefer the simplest profile that fits before
EKS. Verify current region, instance, quota, capacity, pricing, model memory,
license, and budget. If a justified scenario proceeds, validate compatible
OS/driver/CUDA, GPU container runtime, model artifact digest, vLLM or another
justified server, private/authenticated endpoint and streaming, telemetry,
readiness, capacity, cost/lifetime bounds, update, recovery, and teardown.
Measure appropriate time-to-first-token, token latency/throughput, concurrency,
errors, memory/utilization, cold start, cost per request, and recovery with
recorded model, instance, region, runtime, traffic, and configuration. A GPU
instance alone is not inference evidence.

Where justified, preserve and develop EKS capabilities: managed nodes,
private endpoint, CPU/GPU scheduling, compatible accelerated AMIs and NVIDIA
device management, identity, Karpenter or another selected scaler, GitOps,
network/security, workload admission, readiness, rollout/recovery, accelerator
telemetry, cost allocation, and teardown. Select one compatible implementation
for each responsibility rather than stacking overlapping tools. Evaluate a Go
controller/CRD only if it solves a demonstrated need beyond native resources;
it must preserve Nova's authorization and execution boundaries and be tested
for validation, reconciliation, idempotency, observed status, cleanup,
backoff, RBAC, metrics, and restart behavior. Clearly distinguish Kubernetes
unit/envtest from real cluster, scheduler, or GPU evidence.

Keep the previous roadmap's advanced capabilities as **conditional future
work**: distributed GPU training, multi-node accelerators, tensor/pipeline
parallelism, NCCL, specialized GPU scheduling/controllers, high-performance
interconnects, large-scale distributed serving, and specialized cluster
management. Pursue these only with genuine customer requirements, commercial
and technical justification, available infrastructure, authorized budget,
security design, and explicit acceptance criteria. They are not prerequisites
for general platform readiness. A basic single-GPU profile is also not a
universal workload requirement; if a GPU profile is claimed as supported, that
profile still needs its own real end-to-end validation.

The independent [multi-tenant AI inference
project](https://github.com/Bepoadewale/multi-tenant-ai-inference-platform)
may provide lessons about EC2 GPU provisioning, drivers, CUDA, PyTorch,
containers, vLLM, gateways, observability, benchmarking, evaluation, incident
response, automation, and teardown. Do not interrupt, modify, merge, or blindly
copy that project's active work. Its success is not proof of DavDeploy GPU
capability. Review its completed evidence and relevant design at transition.

Every supported profile uses the shared lifecycle: requirements → typed
workload → architecture and dependency validation → capacity/quota and cost →
Terraform generation → authenticated provider plan → actual-plan policy →
exact artifact-bound approval → separate execution authorization →
provisioning and application delivery → independent readiness → observations
→ controlled update and recovery → authorized destroy → independent absence
check. Preserve isolated state/artifacts, ownership inventory, locking,
leases, duplicate-event protection, bounded retries, uncertainty
reconciliation, scoped roles/network, and generated application build
separation. No generated shell or arbitrary cloud commands.

**Acceptance:** current catalogue entries retain their truthful status; newly
supported components use the common composition/execution contracts; selected
representative profiles pass policy and exact approval binding; application
behavior, failure, recovery, costs, evidence, destruction, and independent
absence are proved. Do not claim a profile from a schema, plan, fixture, or
direct operator test alone. The goal does not require every AWS combination
or advanced distributed GPU work.

## Phase 8 — Commercial Validation and Operational Maturity

**Objective:** demonstrate real customer value and reliable operations without
confusing engineering demos with adoption.

Establish appropriate onboarding, workspace/cloud account and repository
connection, model-provider onboarding where relevant, integration guidance,
customer support, incident ownership, feedback, usage/cost reporting, billing
where appropriate, security review, evidence retention, offboarding, credential
revocation, resource ownership, and cleanup. Do not invent a payment provider
or legal decision.

Measure real deployment time, reduced repeated configuration, deployment and
recovery success, policy/budget violations prevented, pricing accuracy,
availability, model/agent use, evaluation regressions, incident response and
restore time, onboarding, satisfaction, and repeat usage only when evidence
exists. Label synthetic tests, same-account pilots, and authorized pilot-user
feedback accurately. Do not invent customers, revenue, traffic, deployments,
production incidents, performance improvement, adoption, or outcomes. If real
customer participation is unavailable, commercial validation remains pending;
continue independent product-readiness work without fabricating proof.

**Acceptance:** authorized real customer or pilot feedback is collected;
supported onboarding, isolation, and workload journeys are validated; support
and incident procedures exist; outcomes and limitations are evidence-based;
commercial claims are supported by verifiable data. A same-account pilot is
not independent customer production adoption.

## Cross-phase lifecycle and end-to-end acceptance

The integrated lifecycle is: customer describes a workload → DavDeploy
interprets all requirements → selects and composes components → resolves
dependencies → validates security/policy → assesses infrastructure and AI
costs → runs relevant tests/evaluations → creates immutable plan → obtains
required approval → receives separate execution authorization → provisions
and deploys → independently verifies readiness → governs applicable runtime
access and budgets → observes operations → detects incidents/regressions →
proposes and authorizes improvements → verifies recovery → exports verifiable
evidence → safely updates or retires the workload.

When this goal eventually becomes active, define exact scenarios and bounded
manifests according to supported profiles, actual need, account capacity, and
authorized budgets. At minimum cover:

1. A minimal website or small application that demonstrates minimum necessary
   infrastructure and no unnecessary AI/cloud services.
2. A multi-component application with persistent data, networking, and
   asynchronous processing, demonstrating dependency resolution, security,
   cost, deployment, health, operations, and teardown.
3. An application with model and agent or retrieval components, demonstrating
   applicable gateway, policy, financial, evaluation, and telemetry controls.
4. A justified self-hosted inference workload on CPU or GPU, demonstrating
   secure access, monitoring, financial/runtime bounds, evaluation, and
   lifecycle for its supported profile.

Across representative scenarios, validate requirement interpretation,
architecture, dependencies, combined cost, policies, exact plan and approval,
separate execution authorization, real behavior, readiness, runtime controls,
monitoring, controlled failure, incident investigation, authorized remediation,
recovery, release/rollback, evidence export, authorized destruction, and
independent absence. Do not launch an expensive workload just to increase
apparent scope. Unavailable quota, capacity, model entitlement, customer
participation, or provider setup must be recorded precisely; leave that gate
unmet and continue independent work.

## Evidence, safety, and financial rules

Classify each capability and each claim explicitly: proposed; source implemented;
static validation; local execution; simulated/fixture; authenticated cloud plan;
direct cloud test; DavDeploy-driven execution; same-account pilot;
cross-account customer evidence; hosted feature; genuine production use. Keep
successful and failed runs, unknown exits, delayed billing, retained data, and
limitations truthful. A passing test, Terraform validation, architecture
diagram, plan, direct cloud experiment, or successful resource creation alone
does not establish production readiness.

Preserve least privilege, tenant isolation, short-lived credentials, customer
ownership, immutable artifact identity, exact-plan approval, separate
execution authorization, durable lifecycle state, atomic claims, idempotency,
leases, bounded retries, recovery from uncertain outcomes, independent
observation, controlled rollback, financial authorization, expiry, evidence
retention, and verified teardown. Agents cannot bypass these controls.
Destroy only resources identified by exact authorized state/ownership
inventory; tags alone are insufficient authority. Track retained data
explicitly; do not equate rollback with database deletion.

Before any future paid run, consult current official documentation, verify
account permissions, region/quotas/capacity and current prices, list billable
resources, define a bounded maximum cost/runtime and exact manifest, obtain
required authorization under the then-active policy, establish teardown and
independent absence checks, export required evidence, and reconcile actual
usage. Available AWS roles do not imply customer consent. This queued goal is
not unlimited spending authority and makes no claims of hard control over
charges outside DavDeploy's authority.

## Engineering documentation and learning outcomes

Use the repository's continuing documentation practice: PR-numbered tickets,
PR descriptions, architecture records, execution journals, status records,
risk registers, runbooks, evidence manifests, genuine screenshots, benchmark,
incident and financial reports. For each major capability explain its problem,
importance, operation, existing-platform relationship, decisions and
alternatives, trade-offs, security and financial implications, failure modes,
troubleshooting, recovery, validation, execution evidence, commercial value,
and limitations. Do not fabricate outputs or evidence.

The work should develop skill in distributed systems and advanced Python/API
engineering; transactional consistency, concurrency, idempotency, leases,
durable workflows, and uncertain-outcome recovery; platform engineering,
Terraform, Kubernetes, GitOps, multitenancy, and self-service; model gateways,
LLMOps/MLOps, evaluations, agents/MCP, RAG, serving, and GPU infrastructure;
policy, AI governance, residency, assurance, artifact integrity, FinOps, and
supply-chain security; and OpenTelemetry, GenAI telemetry, SLOs, incident
response, performance, recovery, and governed remediation. Implement these
capabilities to solve actual customer and engineering needs, not as résumé
checklists.

At completion, produce an engineering/educational report and manual
reproduction and interview-preparation material grounded in real work. Explain
what changed and why, important concepts, architecture and source changes,
infrastructure, investigations and failed approaches, blockers and solutions,
validation and operational evidence, cost, and limitations. Enable the owner to
understand, reproduce, and defend the engineering independently.

## Future transition contract

A future session may activate this goal only after Nova has passed every gate
in `COMPOSED_EXECUTION_GOAL.md` and Nova is formally closed. At that time it
must:

1. Read this goal and the completed Nova handoff; reconcile formal closure
   evidence without redefining Nova completion.
2. Reconcile actual backend and frontend branches, source and deployed versions,
   open/recent PRs, execution-readiness records, architecture catalogue, and
   current hosted behavior.
3. Inspect retained cloud resources, active Terraform monitor/runs, current
   permissions, authorized accounts and regions, costs, quotas, and financial
   boundaries without assuming the account role grants customer authority.
4. Re-audit each capability in the source, tests, deployed evidence, and
   recorded executions using the classifications above; reuse working code and
   do not assume this snapshot is current.
5. Review relevant evidence and lessons in the separate standalone L4 project
   without changing that project.
6. Establish the next dependency-ready implementation package, exact
   acceptance test and resource/cost manifest as needed, PR and numbered
   ticket, evidence path, ledger status, next action, and blockers.
7. Begin only the newly authorized future implementation using the repository's
   PR-only workflow. Preserve active safety rules and obtain required financial
   authorization before paid runs.

Until this transition is valid, all eight phases remain **queued/not started**.
Existing capabilities may be referenced accurately, but overlap does not
promote a future phase to active or complete.

## Persistent phase ledger

Maintain this ledger through future PRs. Update status only with matching
evidence; do not erase historical or superseded capability records. Record
packages, PRs/commits, deployed versions, tests, operation/run identifiers,
cost/budget boundaries, blockers, limitations, and the next exact action in
the supporting repository status/evidence records.

| Phase | Objective | Dependencies | Status at revision | Acceptance evidence / next action |
| --- | --- | --- | --- | --- |
| 1. Composition and gateways | Unified components and governed customer model access | Nova formal closure; current capability re-audit | Queued — not started | Re-audit gateway and workload contracts; then define first supported composition test. |
| 2. Unified FinOps | Infrastructure plus model/agent financial decisions | Pricing and workload usage contracts | Queued — not started | Audit current price coverage, admission consistency, reservations, and billing evidence. |
| 3. Release and evaluation | Governed application, infrastructure, and AI releases | Immutable artifact and approval contracts | Queued — not started | Audit existing release/evaluation evidence; select a measurable representative release. |
| 4. Policy and evidence | Shared security and verifiable assurance | Existing policy, audit, identity, and artifact foundations | Queued — not started | Map policy and evidence coverage; prove cross-tenant and integrity controls. |
| 5. Self-service and agents | Composable golden paths and bounded tools | Supported workload contracts; shared authorization | Queued — not started | Re-audit browser/REST/CLI/MCP, workload patterns, and agent execution evidence. |
| 6. Observability and Day-2 | Correlated operation, incidents, and recovery | Real workload telemetry and execution | Queued — not started | Separate fixture foundations from customer telemetry; define one cross-component case. |
| 7. Governed execution | Extend bounded profiles through full lifecycle | Nova executor and exact-plan lifecycle; cost/quota gates | Queued — not started | Preserve catalogue; select only justified profiles and prove lifecycle per profile. |
| 8. Commercial maturity | Customer value and operational readiness | Supported onboarding and real participation | Queued — not started | Collect actual feedback/outcomes; mark unavailable commercial proof pending. |

## Research references

Use current primary/official documentation during future implementation; check
versions, licenses, advisories, geography, price, quotas, and compatibility at
that time. These are research entry points, not mandatory technology choices.

- AWS Bedrock [Converse API](https://docs.aws.amazon.com/bedrock/latest/userguide/conversation-inference.html),
  [model evaluation](https://docs.aws.amazon.com/bedrock/latest/userguide/evaluation.html),
  [geographic cross-Region inference](https://docs.aws.amazon.com/bedrock/latest/userguide/geographic-cross-region-inference.html),
  [AWS Budgets limitations](https://docs.aws.amazon.com/cost-management/latest/userguide/budgets-managing-costs.html),
  [EKS AI/ML guidance](https://docs.aws.amazon.com/eks/latest/best-practices/aiml-compute.html),
  [accelerated AMIs](https://docs.aws.amazon.com/eks/latest/userguide/ml-eks-optimized-ami.html),
  [GPU device management](https://docs.aws.amazon.com/eks/latest/userguide/device-management-nvidia.html).
- Terraform [provider schema](https://developer.hashicorp.com/terraform/cli/commands/providers/schema)
  and [saved plans](https://developer.hashicorp.com/terraform/cli/commands/plan).
- NVIDIA [GPU Operator](https://docs.nvidia.com/datacenter/cloud-native/gpu-operator/latest/),
  [CUDA](https://docs.nvidia.com/cuda/), [NCCL](https://docs.nvidia.com/deeplearning/nccl/user-guide/docs/);
  inference [vLLM](https://docs.vllm.ai/) and
  [distributed serving](https://docs.vllm.ai/en/latest/serving/parallelism_scaling/).
- Kubernetes [documentation](https://kubernetes.io/docs/),
  [Kueue](https://kueue.sigs.k8s.io/docs/),
  [Karpenter](https://karpenter.sh/docs/), and
  [Kubebuilder](https://book.kubebuilder.io/); training [PyTorch DDP](https://docs.pytorch.org/tutorials/intermediate/ddp_tutorial.html)
  and [MLflow](https://mlflow.org/docs/latest/).
- [OpenTelemetry GenAI conventions](https://github.com/open-telemetry/semantic-conventions-genai),
  [OPA](https://www.openpolicyagent.org/docs/),
  [Promptfoo](https://www.promptfoo.dev/docs/), and
  [Model Context Protocol](https://modelcontextprotocol.io/).
